"""画像から QR コード領域だけを検出して切り出す。"""

import argparse
import importlib.util
import sys
from pathlib import Path

from PIL import Image

_spec = importlib.util.spec_from_file_location(
    "re_generate",
    Path(__file__).with_name("re-generate.py"),
)
_re_generate = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_re_generate)

collect_image_files = _re_generate.collect_image_files
extract_qr_crop = _re_generate.extract_qr_crop


def save_crop(input_path: Path, output_path: Path, margin: int) -> bool:
    try:
        image = Image.open(input_path)
    except OSError as exc:
        print(f"エラー: 画像を開けませんでした ({input_path.name}): {exc}", file=sys.stderr)
        return False

    cropped = extract_qr_crop(image, margin=margin)
    if cropped is None:
        print(f"エラー: QR コード領域を検出できませんでした ({input_path.name})", file=sys.stderr)
        return False

    output_path.parent.mkdir(parents=True, exist_ok=True)
    cropped.save(output_path)
    print(f"切り出しを保存しました: {output_path}")
    return True


def main() -> int:
    parser = argparse.ArgumentParser(
        description="画像から QR コード領域だけを検出して切り出します。",
    )
    parser.add_argument(
        "input",
        nargs="?",
        help="入力画像のパス（省略時は Input フォルダを一括処理）",
    )
    parser.add_argument(
        "-o",
        "--output",
        help="単一ファイル処理時の出力パス",
    )
    parser.add_argument(
        "--input-dir",
        default="Input",
        help="一括処理時の入力フォルダ（既定: Input）",
    )
    parser.add_argument(
        "--output-dir",
        default="Output/cropped",
        help="一括処理時の出力フォルダ（既定: Output/cropped）",
    )
    parser.add_argument(
        "--margin",
        type=int,
        default=20,
        help="切り出し時の余白ピクセル数（既定: 20）",
    )
    args = parser.parse_args()

    if args.input is None:
        input_dir = Path(args.input_dir)
        output_dir = Path(args.output_dir)
        if not input_dir.is_dir():
            print(f"エラー: 入力フォルダが見つかりません: {input_dir}", file=sys.stderr)
            return 1

        image_files = collect_image_files(input_dir)
        if not image_files:
            print(f"エラー: 処理対象の画像がありません: {input_dir}", file=sys.stderr)
            return 1

        success_count = 0
        for input_path in image_files:
            output_path = output_dir / f"{input_path.stem}_cropped.png"
            if save_crop(input_path, output_path, args.margin):
                success_count += 1

        print(f"\n完了: {success_count}/{len(image_files)} 件を切り出しました")
        return 0 if success_count == len(image_files) else 1

    input_path = Path(args.input)
    if not input_path.exists():
        print(f"エラー: 入力ファイルが見つかりません: {input_path}", file=sys.stderr)
        return 1

    output_path = (
        Path(args.output)
        if args.output
        else Path(args.output_dir) / f"{input_path.stem}_cropped.png"
    )
    return 0 if save_crop(input_path, output_path, args.margin) else 1


if __name__ == "__main__":
    raise SystemExit(main())
