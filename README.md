# el-QR 再生成ツール

不鮮明な el-QR（適格請求書などの QR コード）画像を読み取り、鮮明な QR コードとして再生成するスクリプト群です。

## 必要環境

- Python 3.10 以上
- 依存パッケージ: `qrcode`, `opencv-python`, `Pillow`, `pyzbar`（任意）

## セットアップ

```powershell
cd C:\Dev\Python\qr-code
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install qrcode opencv-python Pillow pyzbar
```

## メインスクリプト: `re-generate.py`

不鮮明な QR コード画像を読み取り、内容を復元したうえで PNG / SVG を出力します。

### 基本的な使い方

#### 一括処理（推奨）

`Input` フォルダ内の画像をまとめて処理し、`Output` フォルダに出力します。

```powershell
# Input/ 内の画像を一括処理 → Output/ に出力
python re-generate.py
```

フォルダ構成の例:

```
qr-code/
├── Input/
│   ├── invoice1.jpg
│   └── invoice2.png
├── Output/          # 自動作成
│   ├── invoice1.png
│   ├── invoice1.svg
│   ├── invoice2.png
│   └── invoice2.svg
└── re-generate.py
```

各画像の読み取り結果はコンソールに表示されます。

```
入力フォルダ: Input
出力フォルダ: Output
処理対象: 2 件

=== invoice1.jpg ===
読み取った内容:
（QR コードの文字列）

PNG を保存しました: Output\invoice1.png
SVG を保存しました: Output\invoice1.svg
```

#### 単一ファイルの処理

```powershell
# 1 枚だけ処理（出力先は Output/ フォルダ）
python re-generate.py blurry_invoice.jpg

# 出力ファイル名を指定
python re-generate.py blurry_invoice.jpg -o regenerated
# → regenerated.png, regenerated.svg
```

### オプション

| オプション | 説明 | 既定値 |
|-----------|------|--------|
| `input` | 入力画像のパス（省略時は一括処理） | — |
| `-o`, `--output` | 単一ファイル処理時の出力ベース名（拡張子なし） | `Output/<入力ファイル名>` |
| `--input-dir` | 一括処理時の入力フォルダ | `Input` |
| `--output-dir` | 一括処理時の出力フォルダ | `Output` |
| `--box-size` | 再生成 PNG のモジュールサイズ（ピクセル） | `20` |
| `--border` | 再生成 PNG の余白モジュール数 | `4` |
| `--png-only` | PNG のみ出力 | — |
| `--svg-only` | SVG のみ出力 | — |

### 使用例

```powershell
# Input / Output フォルダを指定して一括処理
python re-generate.py --input-dir Input --output-dir Output

# PNG のみ、大きめサイズで一括出力
python re-generate.py --png-only --box-size 30

# 単一ファイルを SVG のみ出力（印刷・拡大向け）
python re-generate.py scan.jpg --svg-only
```

### 出力

- **PNG**: ラスター画像。画面表示や一般的な利用向け。
- **SVG**: ベクター画像。拡大しても劣化しにくく、印刷向け。
- 各画像の読み取り内容はコンソールに表示されます。

### 読み取りの仕組み

請求書のように QR コード以外の文字や情報を含む画像では、まず QR コード領域だけを切り出してから読み取りを試みます。

1. 複数スケール（3x〜4x を優先）で QR コードの位置（4隅）を検出
2. 画像の 35% を超える巨大な領域は誤検出として除外
3. デコードに成功した候補を優先して切り出し
4. 切り出した画像を拡大しながらデコード（最大 5 倍）
5. 読み取った内容から QR コードを再生成

デコーダーは OpenCV を主に使用し、pyzbar が利用可能な場合は併用します。

## 補助スクリプト: `extract-qr-code.py`

請求書画像などから QR コード部分だけを切り出すスクリプトです。`re-generate.py` と同じ検出ロジックを使います。再生成せず切り出しだけ確認したい場合や、手動トリミング前の確認に使います。

```powershell
# 1 枚切り出し
python extract-qr-code.py invoice.jpg -o cropped.png

# Input/ 内を一括切り出し → Output/cropped/
python extract-qr-code.py
```

OpenCV の `QRCodeDetector.detect()` で QR の4隅を検出し、余白付きで矩形切り出しします。

> **注意:** QR コードの位置検出に失敗する場合があります（QR が小さい、不鮮明、周囲の文字と干渉するなど）。その場合は解像度の高い画像を使うか、手動で QR 部分を切り取ってから `re-generate.py` を実行してください。

## トラブルシューティング

| 症状 | 対処 |
|------|------|
| QR コードを読み取れない | `extract-qr-code.py` で切り出しを試す、解像度を上げる、QR 部分だけ手動トリミング |
| QR 領域の検出に失敗する | QR が小さすぎる・不鮮明な可能性あり。高解像度の画像を使う |
| 切り出しは成功するが読み取れない | 撮影のブレ・影が強い可能性あり。別角度・明るさで再撮影 |
| `入力ファイルが見つかりません` | ファイルパスを確認する。相対パスはスクリプト実行時のカレントディレクトリ基準 |
| pyzbar の DLL エラー | `re-generate.py` は OpenCV でもデコード可能なため、そのまま利用できる（pyzbar 不要） |
