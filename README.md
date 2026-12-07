# kicad-verif

**日本語** | [English](README.en.md)

**AI コーディングエージェントによる KiCad PCB / PCBA 設計のための、ステージゲート付き検証ハーネス＆階層型スキル群**（Lauren Tan 氏の [`pstack`](https://github.com/cursor/plugins/tree/main/pstack) にインスパイアされた設計）。

AI エージェントは数分で KiCad の回路図や PCB 配置・自動配線を生成できますが、LED の逆極性、IC ピンの定格超過（`EN` ピン 7V 定格に 12V 印加など）、Via-in-Pad によるはんだ不良、15 mm の裏面スイッチング迂回、あるいは「修正しただけで再監査を通さず次工程へ進む」といった致命的なミスを静かに混入させがちです。

**`kicad-verif`** は、実際のハードウェア設計で発生したフェイルパターンを **「機械的な CI 強制チェック」＋「SHA-256 ハッシュ紐付きのハードステージゲート」＋「独立サブエージェント監査」** の階層構造に落とし込み、証拠を示さない限り次のフェーズへ進めない制約をエージェントに課します。

---

## アーキテクチャ

```text
kicad-verif/
├─ plugin.json                         # プラグインマニフェスト
├─ skills/
│  ├─ kicad-verif/
│  │  ├─ SKILL.md                      # フロントドア＆ハードゲート・ステートマシン
│  │  └─ playbooks/                    # ステージ別実行プレイブック（1ステージずつ進行）
│  │     ├─ stage-0-requirements.md    # 機械制約・ネジ頭クリアランス・逆挿し安全・熱/EMI目標
│  │     ├─ stage-1-schematic.md       # 実 LCSC/MPN 品番確定・データシート1対1照合・ERC=0
│  │     ├─ stage-2-placement.md       # 未配線配置ロック・Buck 2mm以内密着・45°配置・配置DRC=0
│  │     ├─ stage-3-routing.md         # Freerouting前提・電流別線幅・全層ベタ・スティッチングビア
│  │     └─ stage-4-release.md         # --schematic-parity・物理監査レポート・Gerber/BOM/CPL
│  └─ principles/                      # 不変のエンジニアリング原則（条件一致で動的参照）
│     ├─ INDEX.md
│     ├─ datasheet-ground-truth.md     # 仮品番禁止・60℃ディレーティング・極性/面取り厳密一致
│     ├─ edge-not-center.md            # 中心ではなく銅箔/レジスト端間距離で計算
│     ├─ thermal-and-emi-first.md      # F.Cu含む全層GNDベタ・フィレット・45°・Via-in-Pad禁止
│     ├─ tool-fit-routing.md           # 狭ピッチICはFreerouting前提（簡易グリッドルータ禁止）
│     └─ no-unverified-progression.md  # 上流修正時は該当ステージへ差し戻し＆再監査必須
├─ agents/                             # 独立した敵対的監査サブエージェント定義
│  ├─ datasheet-auditor.md             # Stage 1: データシート原文 vs 回路図/BOM 1対1監査
│  ├─ placement-auditor.md             # Stage 2: 実パッド座標計算＆向き・Buck密着監査
│  └─ routing-auditor.md               # Stage 3–4: 物理監査レポート・EMI/DFM・Parity監査
├─ scripts/                            # 依存ゼロ（Python標準ライブラリのみ）の検証・CIツール
│  ├─ ci_verify.py                     # 統合CIランナー：kicad-cli ERC/DRC JSON ＋ 物理監査(--strict)
│  ├─ gate_check.py                    # SHA-256ハッシュ紐付きステージゲート lock / verify / status
│  └─ audit_pcb.py                     # ネット別配線長/線幅/ビア数 ＋ Via-in-Pad/レジストダム/90°折れ検出
└─ .github/workflows/
   └─ kicad-verif.yml                  # GitHub Actions CIテンプレート（KiCadコンテナ＋ci_verify.py）
```

---

## 機械的 CI 強制監査 ＋ ハッシュロック・ステージゲート

`pstack` の思想に倣い、サブエージェントの目視・レビュー任せにせず、**可能な限り CI / CLI で機械的に発見**したうえでゲートをロックします：

1. **機械的 CI ゲート（`scripts/ci_verify.py`）**
   - `kicad-cli sch erc` / `kicad-cli pcb drc --format json`（Stage 4 では `--schematic-parity` 付き）を実行し、`unconnected_items`・`shorting_items`・`tracks_crossing`・`via_dangling`・`courtyards_overlap`・`hole_clearance`・`silk_over_copper`・`net_conflict` を機械的に 0 件強制。
   - `scripts/audit_pcb.py --strict` を実行し、**Via-in-Pad**、**ソルダーマスクダム不足（< 0.30 mm）**、**`F.Cu` GND ベタ欠落**、**ゾーンのフィレット/孤立島除去漏れ**、**末尾数字なしリファレンス番号** を自動検出して FAIL させます。
2. **独立サブエージェント監査**
   - 機械 CI を通過した後、独立したサブエージェント（異種モデル推奨）が `agents/*.md` に定義された必須行動（実パッド座標計算、データシート照合等）を実行し、`VERDICT: GO` / `NO-GO` を発行。
3. **SHA-256 ハッシュロック（`scripts/gate_check.py`）**
   ```bash
   python3 scripts/gate_check.py lock \
     --dir path/to/pcb \
     --stage 2 \
     --auditor "GPT-6.2 Sol High" \
     --verdict GO \
     --files MyBoard.kicad_pcb
   ```
   監査通過後にファイルが **1 バイトでも編集されるとハッシュが不一致**となり、`gate_check.py verify` が非ゼロ終了して次ステージへの進行をブロックします（「修正した＝監査通過」の防止）。

---

## クイックスタート

```bash
git clone https://github.com/loutlot/kicad-verif.git

# Stage 3 の機械的 CI 検証を実行
python3 scripts/ci_verify.py --stage 3 --pcb /path/to/board.kicad_pcb --dir /path/to/pcb --check-prev-gate

# 物理 PCB 監査レポートを生成（--strict で DFM/EMI 違反時に非ゼロ終了）
python3 scripts/audit_pcb.py /path/to/board.kicad_pcb --out audit_report.md --strict

# 全ステージ（0〜4）のゲート状態を確認
python3 scripts/gate_check.py status --dir /path/to/pcb
```

### AI コーディングエージェントでの利用
Claude Code / Cursor / Codex / Antigravity 等のエージェントに `skills/kicad-verif/SKILL.md` を読み込ませ（またはスキルディレクトリへシンボリックリンクし）、Stage 0 から開始してください。

---

## ライセンス

MIT License — [LICENSE](LICENSE) を参照してください。
