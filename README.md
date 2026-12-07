# kicad-verif

**日本語** | [English](README.en.md)

AI エージェントで KiCad の PCB / PCBA を設計するための、ステージゲート付き検証ハーネス（スキル群）です。[`pstack`](https://github.com/cursor/plugins/tree/main/pstack) の構造を参考にしています。

次のステージへ進むには、**機械チェックの PASS** と **独立監査の GO** が必要です。通過後に対象ファイルが変わると、ゲートは無効になります。

## 考え方

- **基板固有の値はスキルに書かない。** 線幅・距離・ビア数などは、プロジェクトごとの `kicad-verif.json` に要件・部品・製造条件から決めて書きます。
- **FAIL は例外不可。** その基板自身が宣言した制限の違反と、KiCad のエラーです。
- **WARN は修正するか、理由を記録して例外にする。** 一般的なベストプラクティスです。例：全ての銅層の空き領域には GND ベタを置く（アンテナ、静電容量センサ、絶縁距離、インピーダンス制御、専用電源プレーンなどの理由があれば `waivers/` に記録）。
- **検査できなかったら FAIL。** ツールのエラー、想定外のレポート、ファイル欠落は合格扱いにしません。

## ステージ

| # | 内容 | 機械チェック |
|---|---|---|
| 0 | 要件と設計条件 | プロファイル記入、製造下限値（`fab_minimums`）の宣言、15項目のリスク全てに適用/非適用の判断 |
| 1 | 回路図と BOM | ERC、BOM の網羅性とプレースホルダ |
| 2 | 配置 | KiCad の基板設定が製造下限より緩くないか、ネットリストと基板の照合、DRC、重要パッド間距離 |
| 3 | 配線とベタ | DRC（ゾーン再充填）、未配線0、配置が Stage 2 と同一、GND ベタ、ネット別制限、Via-in-Pad |
| 4 | 出図 | Stage 3 の全項目、回路図パリティ、BOM、CPL と基板の全行照合、製造指示書、Gerber/ドリル生成とロック |

KiCad 側で無効化・除外されたチェックも WARN として表示されます。

## 使い方

```bash
git clone https://github.com/loutlot/kicad-verif.git
cp kicad-verif/examples/kicad-verif.json <KiCadプロジェクト>/   # 記入する

python3 kicad-verif/scripts/ci_verify.py  --dir <プロジェクト> --stage 0
# 独立した監査役が audits/stage-0.md を書く（INPUTS: <digest> と VERDICT: GO）
python3 kicad-verif/scripts/gate_check.py lock   --dir <プロジェクト> --stage 0 --auditor "<モデル名>" --audit audits/stage-0.md
python3 kicad-verif/scripts/gate_check.py status --dir <プロジェクト>
```

エージェントには `skills/kicad-verif/SKILL.md` を読み込ませてください。必要なものは Python 3.9 以上と `kicad-cli` です（場所は `KICAD_CLI` で指定可能）。

完成済みの基板を後からレビューするときは、コピーに対して `ci_verify.py ... --review` を使います（ゲートはロックできません）。

## 構成

```text
skills/kicad-verif/   SKILL.md と ステージ別 playbooks
skills/principles/    設計原則と一次資料
agents/               監査役の指示
scripts/              ci_verify.py / gate_check.py / audit_pcb.py（標準ライブラリのみ）
examples/             プロファイルと例外ファイルの雛形
tests/                回帰テスト（KiCad 不要）
```

## 限界

- ゲートは**手順の抜けやミスを防ぐ仕組み**で、改ざん耐性はありません。監査役の名前やレポートは署名されていません。強制したい場合は、自分が管理する CI で `ci_verify.py` を再実行してください。
- リターンパス、ループ面積、熱、絶縁距離の妥当性などは機械判定できず、監査役のレビューが必要です。
- パッド形状は矩形・角丸・円・長円に対応します（カスタム形状は矩形として近似）。レジストの判定は KiCad DRC と製造側の確認を使ってください。
- KiCad 10.0.4 で動作確認しています。KiCad 9 は未検証です。

## ライセンス

MIT License — [LICENSE](LICENSE)
