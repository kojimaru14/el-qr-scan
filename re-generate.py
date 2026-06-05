"""不鮮明な el-QR 画像を読み取り、鮮明な QR コードとして再生成する。"""

import argparse
import sys
from pathlib import Path

import cv2
import numpy as np
import qrcode
import qrcode.image.svg
from PIL import Image, ImageEnhance, ImageFilter, ImageOps

try:
    from pyzbar.pyzbar import decode as decode_with_pyzbar
except (ImportError, OSError):
    decode_with_pyzbar = None

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff", ".webp"}


def preprocess_variants(image: Image.Image) -> list[tuple[str, Image.Image]]:
    """読み取り成功率を上げるため、複数の前処理パターンを返す。"""
    gray = image.convert("L")
    variants: list[tuple[str, Image.Image]] = [("original", image)]

    contrast = ImageEnhance.Contrast(gray).enhance(2.0)
    sharp = contrast.filter(ImageFilter.SHARPEN)
    variants.extend(
        [
            ("grayscale", gray),
            ("contrast", contrast),
            ("sharpen", sharp),
            ("autocontrast", ImageOps.autocontrast(gray)),
            ("equalize", ImageOps.equalize(gray)),
            ("binary_128", gray.point(lambda p: 255 if p > 128 else 0, mode="1")),
            ("binary_160", gray.point(lambda p: 255 if p > 160 else 0, mode="1")),
        ]
    )
    return variants


def pil_to_bgr(image: Image.Image) -> np.ndarray:
    return cv2.cvtColor(np.array(image.convert("RGB")), cv2.COLOR_RGB2BGR)


def bgr_to_pil(array: np.ndarray) -> Image.Image:
    return Image.fromarray(cv2.cvtColor(array, cv2.COLOR_BGR2RGB))


MAX_QR_SIZE_RATIO = 0.35
MIN_QR_SIZE_RATIO = 0.03
MIN_QR_ASPECT_RATIO = 0.6
MAX_QR_ASPECT_RATIO = 1.6
DETECT_SCALES = (3.0, 4.0, 2.0, 1.5, 1.0)


def detect_qr_points(detector: cv2.QRCodeDetector, bgr: np.ndarray) -> np.ndarray | None:
    """OpenCV で QR コードの4隅を検出する。"""
    ok, points = detector.detect(bgr)
    if ok and points is not None:
        return points[0]
    return None


def crop_from_points(
    bgr: np.ndarray,
    points: np.ndarray,
    margin: int,
) -> np.ndarray:
    height, width = bgr.shape[:2]
    x_min = max(0, int(points[:, 0].min()) - margin)
    x_max = min(width, int(points[:, 0].max()) + margin)
    y_min = max(0, int(points[:, 1].min()) - margin)
    y_max = min(height, int(points[:, 1].max()) + margin)
    return bgr[y_min:y_max, x_min:x_max]


def is_plausible_qr_bbox(box_width: int, box_height: int, image_width: int, image_height: int) -> bool:
    """QR コードらしいサイズ・縦横比かどうかを判定する。"""
    if box_width <= 0 or box_height <= 0:
        return False

    width_ratio = box_width / image_width
    height_ratio = box_height / image_height
    aspect_ratio = box_width / box_height

    if width_ratio > MAX_QR_SIZE_RATIO or height_ratio > MAX_QR_SIZE_RATIO:
        return False
    if width_ratio < MIN_QR_SIZE_RATIO or height_ratio < MIN_QR_SIZE_RATIO:
        return False
    if not (MIN_QR_ASPECT_RATIO <= aspect_ratio <= MAX_QR_ASPECT_RATIO):
        return False
    return True


def try_decode_bgr(detector: cv2.QRCodeDetector, bgr: np.ndarray) -> str | None:
    for scale in (1.0, 2.0, 3.0, 4.0, 5.0):
        scaled = bgr if scale == 1.0 else cv2.resize(bgr, None, fx=scale, fy=scale)
        data, _, _ = detector.detectAndDecode(scaled)
        if data:
            return data
    return None


def score_qr_candidate(
    detector: cv2.QRCodeDetector,
    source_bgr: np.ndarray,
    points: np.ndarray,
    detect_scale: float,
    margin: int,
) -> tuple[int, np.ndarray, bool] | None:
    """検出候補を採点する。スコア・切り出し画像・デコード成否を返す。"""
    original_points = points / detect_scale
    image_height, image_width = source_bgr.shape[:2]
    x_min = max(0, int(original_points[:, 0].min()) - margin)
    x_max = min(image_width, int(original_points[:, 0].max()) + margin)
    y_min = max(0, int(original_points[:, 1].min()) - margin)
    y_max = min(image_height, int(original_points[:, 1].max()) + margin)
    box_width = x_max - x_min
    box_height = y_max - y_min

    if not is_plausible_qr_bbox(box_width, box_height, image_width, image_height):
        return None

    crop = source_bgr[y_min:y_max, x_min:x_max]
    if crop.size == 0:
        return None

    decoded = try_decode_bgr(detector, crop)
    aspect_ratio = box_width / box_height
    size_ratio = max(box_width / image_width, box_height / image_height)

    score = 0
    if decoded:
        score += 1000
    score += int((1.0 - size_ratio) * 100)
    score += int((1.0 - abs(1.0 - aspect_ratio)) * 50)
    return score, crop, decoded is not None


def find_best_qr_crop(
    detector: cv2.QRCodeDetector,
    source_bgr: np.ndarray,
    margin: int,
    scales: tuple[float, ...] = DETECT_SCALES,
) -> np.ndarray | None:
    """複数スケールの検出結果から最も信頼できる QR 領域を選ぶ。"""
    best_decoded: tuple[int, np.ndarray] | None = None
    best_plausible: tuple[int, np.ndarray] | None = None

    for detect_scale in scales:
        scaled = (
            source_bgr
            if detect_scale == 1.0
            else cv2.resize(source_bgr, None, fx=detect_scale, fy=detect_scale)
        )
        points = detect_qr_points(detector, scaled)
        if points is None:
            continue

        candidate = score_qr_candidate(detector, source_bgr, points, detect_scale, margin)
        if candidate is None:
            continue

        score, crop, decoded = candidate
        if decoded:
            if best_decoded is None or score > best_decoded[0]:
                best_decoded = (score, crop)
        elif best_plausible is None or score > best_plausible[0]:
            best_plausible = (score, crop)

    if best_decoded is not None:
        return best_decoded[1]
    if best_plausible is not None:
        return best_plausible[1]
    return None


def extract_qr_crop(image: Image.Image, margin: int = 20) -> Image.Image | None:
    """請求書画像などから QR コード領域だけを切り出す。"""
    detector = cv2.QRCodeDetector()
    bgr = pil_to_bgr(image)

    crop = find_best_qr_crop(detector, bgr, margin)
    if crop is not None:
        return bgr_to_pil(crop)

    for _, variant in preprocess_variants(image):
        variant_bgr = pil_to_bgr(variant)
        crop = find_best_qr_crop(detector, variant_bgr, margin, scales=(2.0, 3.0, 4.0))
        if crop is not None:
            return bgr_to_pil(crop)

    if decode_with_pyzbar is not None:
        for _, variant in preprocess_variants(image):
            for result in decode_with_pyzbar(variant):
                rect = result.rect
                crop = variant.crop(
                    (
                        max(0, rect.left - margin),
                        max(0, rect.top - margin),
                        rect.left + rect.width + margin,
                        rect.top + rect.height + margin,
                    )
                )
                return crop

    return None


def decode_with_opencv(image: Image.Image) -> str | None:
    return try_decode_bgr(cv2.QRCodeDetector(), pil_to_bgr(image))


def decode_from_image(image: Image.Image) -> str | None:
    """画像から QR コードの内容を抽出する。失敗時は None。"""
    images_to_try: list[Image.Image] = [image]
    cropped = extract_qr_crop(image)
    if cropped is not None:
        images_to_try.insert(0, cropped)

    for candidate in images_to_try:
        for _, variant in preprocess_variants(candidate):
            if decode_with_pyzbar is not None:
                for result in decode_with_pyzbar(variant):
                    return result.data.decode("utf-8")

            data = decode_with_opencv(variant)
            if data:
                return data
    return None


def regenerate_png(data: str, output_path: Path, box_size: int, border: int) -> None:
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=box_size,
        border=border,
    )
    qr.add_data(data)
    qr.make(fit=True)
    qr.make_image(fill_color="black", back_color="white").save(output_path)


def regenerate_svg(data: str, output_path: Path) -> None:
    factory = qrcode.image.svg.SvgPathImage
    img = qrcode.make(data, image_factory=factory)
    img.save(output_path)


def collect_image_files(input_dir: Path) -> list[Path]:
    return sorted(
        path
        for path in input_dir.iterdir()
        if path.is_file() and path.suffix.lower() in IMAGE_EXTENSIONS
    )


def process_image(
    input_path: Path,
    output_base: Path,
    *,
    box_size: int,
    border: int,
    write_png: bool,
    write_svg: bool,
) -> bool:
    """1 枚の画像を処理する。成功時 True、失敗時 False。"""
    try:
        image = Image.open(input_path)
    except OSError as exc:
        print(f"エラー: 画像を開けませんでした ({input_path.name}): {exc}", file=sys.stderr)
        return False

    data = decode_from_image(image)
    if data is None:
        print(
            f"エラー: QR コードを読み取れませんでした ({input_path.name})",
            file=sys.stderr,
        )
        return False

    print(f"\n=== {input_path.name} ===")
    print("読み取った内容:")
    print(data)

    output_base.parent.mkdir(parents=True, exist_ok=True)

    if write_png:
        png_path = output_base.with_suffix(".png")
        regenerate_png(data, png_path, box_size, border)
        print(f"PNG を保存しました: {png_path}")

    if write_svg:
        svg_path = output_base.with_suffix(".svg")
        regenerate_svg(data, svg_path)
        print(f"SVG を保存しました: {svg_path}")

    return True


def process_batch(
    input_dir: Path,
    output_dir: Path,
    *,
    box_size: int,
    border: int,
    write_png: bool,
    write_svg: bool,
) -> int:
    """Input フォルダ内の画像を一括処理する。"""
    if not input_dir.is_dir():
        print(f"エラー: 入力フォルダが見つかりません: {input_dir}", file=sys.stderr)
        return 1

    image_files = collect_image_files(input_dir)
    if not image_files:
        print(f"エラー: 処理対象の画像がありません: {input_dir}", file=sys.stderr)
        return 1

    output_dir.mkdir(parents=True, exist_ok=True)
    print(f"入力フォルダ: {input_dir}")
    print(f"出力フォルダ: {output_dir}")
    print(f"処理対象: {len(image_files)} 件")

    success_count = 0
    for input_path in image_files:
        output_base = output_dir / input_path.stem
        if process_image(
            input_path,
            output_base,
            box_size=box_size,
            border=border,
            write_png=write_png,
            write_svg=write_svg,
        ):
            success_count += 1

    print(f"\n完了: {success_count}/{len(image_files)} 件を処理しました")
    return 0 if success_count == len(image_files) else 1


def main() -> int:
    parser = argparse.ArgumentParser(
        description="不鮮明な el-QR 画像を読み取り、鮮明な QR コードとして再生成します。",
    )
    parser.add_argument(
        "input",
        nargs="?",
        help="入力画像のパス（省略時は Input フォルダを一括処理）",
    )
    parser.add_argument(
        "-o",
        "--output",
        help="単一ファイル処理時の出力ベース名（拡張子なし）",
    )
    parser.add_argument(
        "--input-dir",
        default="Input",
        help="一括処理時の入力フォルダ（既定: Input）",
    )
    parser.add_argument(
        "--output-dir",
        default="Output",
        help="一括処理時の出力フォルダ（既定: Output）",
    )
    parser.add_argument(
        "--box-size",
        type=int,
        default=20,
        help="再生成 PNG のモジュールサイズ（ピクセル、既定: 20）",
    )
    parser.add_argument(
        "--border",
        type=int,
        default=4,
        help="再生成 PNG の余白モジュール数（既定: 4）",
    )
    parser.add_argument(
        "--png-only",
        action="store_true",
        help="PNG のみ出力する",
    )
    parser.add_argument(
        "--svg-only",
        action="store_true",
        help="SVG のみ出力する",
    )
    args = parser.parse_args()

    write_png = not args.svg_only
    write_svg = not args.png_only

    if args.input is None:
        return process_batch(
            Path(args.input_dir),
            Path(args.output_dir),
            box_size=args.box_size,
            border=args.border,
            write_png=write_png,
            write_svg=write_svg,
        )

    input_path = Path(args.input)
    if not input_path.exists():
        print(f"エラー: 入力ファイルが見つかりません: {input_path}", file=sys.stderr)
        return 1

    output_base = Path(args.output) if args.output else Path(args.output_dir) / input_path.stem
    if process_image(
        input_path,
        output_base,
        box_size=args.box_size,
        border=args.border,
        write_png=write_png,
        write_svg=write_svg,
    ):
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
