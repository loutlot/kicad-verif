# kicad-verif

**日本語** | [English](README.en.md)

AI エージェントと一緒に **KiCad の PCB / PCBA を設計・検証し、製造に出せるデータ（Gerber / ドリル / BOM / CPL）まで仕上げる**ための、ステージゲート付き検証ハーネス＆スキル集です。[`pstack`](https://github.com/cursor/plugins/tree/main/pstack) の構造を参考にしています。

| 2D レイアウト（KiCad） | 3D プレビュー |
| :---: | :---: |
| ![KiCad 2D PCB layout example](docs/images/example-pcb-2d.png) | ![KiCad 3D PCB render example](docs/images/example-pcb-3d.png) |

*`kicad-verif` のワークフローで設計・検証した基板の例（LED リング付き HAT 基板）*

## これで何ができるか

AI エージェントに基板設計を任せると、「ERC / DRC のエラーを無視して先に進む」「製造業者の下限より緩いルールで配線してしまう」「未配線や部品の食い違いを残したまま出図する」といった事故が起きがちです。

`kicad-verif` は、設計プロセスを **5 つのステージ（要件 → 回路図 → 配置 → 配線 → 出図）** に分割し、各ステージの通過条件を機械チェックと独立監査で縛ることで、AI 主導の基板設計を現実的に回せるようにします。

- **ゼロからの PCB / PCBA 設計をステージごとに進行管理**
  要件・製造条件の宣言から、回路図、配置、配線・GND ベタ、最終の Gerber / ドリル / BOM / CPL 出図まで、順番を飛ばさずに進められます。
- **KiCad 連携の自動検証（外部ライブラリ不要）**
  `kicad-cli` と Python 標準ライブラリだけで、ERC / DRC、未配線チェック、ネットリストと基板の照合、GND ベタ、Via-in-Pad、BOM / CPL の整合性などを自動検査します。
- **手戻り・改変の自動検知**
  各ステージを通過すると入力ファイルのダイジェストを含めてゲートがロックされます。後から回路図や基板を変更するとゲートが自動で無効になり、再検証が必要になります。
- **既存基板のレビューにも利用可能**
  完成済みの KiCad プロジェクトに対しても、`--review` モードで機械チェックを走らせて問題点を洗い出せます。

## ステージの流れ

次のステージへ進むには、**機械チェックの PASS** と **独立した監査役（別エージェント等）の GO** の両方が必要です。

| Stage | フェーズ | 主な機械チェック |
| :---: | --- | --- |
| **0** | 要件と設計条件 | プロファイル記入、製造下限値（`fab_minimums`）の宣言、15 項目のリスク判断 |
| **1** | 回路図と BOM | ERC、BOM の網羅性とプレースホルダ検出 |
| **2** | 部品配置 | 基板設定が製造下限より緩くないか、ネットリストと基板の照合、DRC、重要パッド間距離 |
| **3** | 配線とベタ | ゾーン再充填込みの DRC、未配線 0、Stage 2 から配置が変わっていないこと、GND ベタ、ネット別制限、Via-in-Pad |
| **4** | 出図 | Stage 3 の全項目、回路図パリティ、BOM / CPL と基板の全行照合、製造指示書、Gerber / ドリル生成とロック |

※ KiCad 側で無効化・除外されたチェック項目も WARN として可視化されます。

## 設計方針

- **基板固有の数値はスキルに書かない**
  線幅・クリアランス・ビア数などは、プロジェクトごとの `kicad-verif.json` に要件・部品・製造条件から決めて記述します。
- **FAIL は例外不可**
  その基板自身が宣言した制限の違反や KiCad のエラーは、例外扱いにして通過できません。
- **WARN は修正するか、理由を記録して例外（waiver）にする**
  一般的なベストプラクティス（例：空き銅層への GND ベタ配置）は、アンテナ・静電容量センサ・絶縁距離・インピーダンス制御・専用電源プレーン等の正当な理由があれば `waivers/` に記録して通過できます。
- **検査できなければ FAIL（Fail closed）**
  ツールのエラー、想定外のレポート形式、ファイル欠落は合格扱いにしません。

## クイックスタート

### 必要なもの
- Python 3.9 以上（標準ライブラリのみで動作）
- `kicad-cli`（パスが異なる場合は環境変数 `KICAD_CLI` で指定可能。KiCad 10.0.4 で動作確認済み）

### 1. スキルを AI エージェントに入れる

リポジトリを clone して、お使いの AI エージェント（Cursor / Claude Code / Codex 等）のスキルディレクトリに配置するか、チャットで直接読み込ませます。

```bash
git clone https://github.com/loutlot/kicad-verif.git

# 例: Cursor / Claude Code にスキルとして登録する場合
ln -s "$(pwd)/kicad-verif/skills/kicad-verif" ~/.cursor/skills/kicad-verif
# または ~/.claude/skills/kicad-verif など、お使いの環境のスキル配置先へ
```

配置が面倒な場合は、AI エージェントにそのまま頼むだけでも OK です。

```text
https://github.com/loutlot/kicad-verif を clone して、この環境のスキルとして使えるように入れて。
```

### 2. スキルを呼び出して開発を始める

あとは普段のチャットで `/kicad-verif`（または「`kicad-verif` スキルを使って〜」）と呼び出すだけです。エージェントが `kicad-verif.json` のセットアップから、各ステージの機械チェック・独立監査・ゲートロックまで順に進めてくれます。

**ゼロから基板を設計するとき：**

```text
/kicad-verif USB-C 給電・ESP32-S3 搭載のセンサー基板を設計したい。JLCPCB の 4 層 PCBA 前提で Stage 0 から進めて。
```

**既存の KiCad 基板をレビューしたいとき：**

```text
/kicad-verif この KiCad プロジェクトのコピーを作って、--review で Stage 4 までチェックして問題点を洗い出して。
```

### 手動で検証コマンドを実行する場合

エージェント任せではなく自分で直接コマンドを叩く場合は、プロジェクトに `kicad-verif.json` をコピーしたうえで以下を実行します。

```bash
cp kicad-verif/examples/kicad-verif.json <KiCadプロジェクト>/   # 基板の要件・製造条件を記入

# 1. 機械チェックを実行
python3 kicad-verif/scripts/ci_verify.py --dir <プロジェクト> --stage 0

# 2. 独立した監査役が audits/stage-0.md を作成（INPUTS: <digest> と VERDICT: GO を記載）

# 3. ゲートをロックして次のステージへ
python3 kicad-verif/scripts/gate_check.py lock \
  --dir <プロジェクト> --stage 0 --auditor "<モデル名>" --audit audits/stage-0.md

# 現在の進行状況を確認
python3 kicad-verif/scripts/gate_check.py status --dir <プロジェクト>

# 既存基板のレビュー専用実行（ゲートはロックされません）
python3 kicad-verif/scripts/ci_verify.py --dir <プロジェクトのコピー> --stage 4 --review
```

## リポジトリ構成

```text
skills/kicad-verif/   SKILL.md とステージ別プレイブック
skills/principles/    設計原則と一次資料
agents/               独立監査役向けの指示
scripts/              ci_verify.py / gate_check.py / audit_pcb.py（標準ライブラリのみ）
examples/             kicad-verif.json と例外（waiver）ファイルの雛形
tests/                回帰テスト（KiCad 不要で実行可能）
```

## 限界と注意点

- ゲートは**手順の抜けやうっかりミスを防ぐ仕組み**であり、改ざん耐性はありません（監査役名やレポートは暗号署名されません）。厳密に強制したい場合は、管理下の CI で `ci_verify.py` を再実行してください。
- リターンパス、ループ面積、放熱、絶縁距離の妥当性などは機械判定できないため、独立監査役のレビューが前提です。
- パッド形状は矩形・角丸・円・長円に対応します（カスタム形状は矩形として近似）。レジストの判定は KiCad DRC と製造業者側の確認を併用してください。
- KiCad 10.0.4 で動作確認しています（KiCad 9 は未検証）。

## ライセンス

MIT License — [LICENSE](LICENSE)
