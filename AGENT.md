# AGENT.md — AI Agent 安装 / 配置 / 运行手册

本文件的读者是 AI agent（Claude、Codex、DeepSeek Harness 等），不是人。按顺序执行，
每一步都有**验收判据**；判据不满足时不要继续下一步。

目标：在一台新的 macOS 或 WSL2 机器上，把 CRISPRessoBatchs 装好、跑通自带 demo、
再跑通用户的真实数据，最后产出一份可复现的结果目录。

**TL;DR（Linux/macOS，已装 conda 时）**

```bash
git clone https://github.com/<your-account>/CRISPRessoBatchs.git
cd CRISPRessoBatchs
conda env create -f environment.yml && conda activate crispresso2_env
pip install -e .
crispressobatchs doctor
python examples/make_demo_data.py && \
crispressobatchs batch --mode paired --fq-dir examples/demo/rawdata \
  --batch-amp examples/demo/batch_amp_demo.tsv --out-dir examples/demo/out
```

`doctor` 全绿、demo 输出 `Succeeded: 2, Failed: 0` 即视为安装成功。

---

## 0. 硬约束（先读，避免做错方向）

1. **CRISPResso2 只能从 bioconda 装**。`pip install crispresso2` 会失败或装出不可用版本，不要尝试。
2. **Windows 原生不支持**。请用户在 WSL2（Ubuntu）里操作；检测到 `uname -s` 为 `MINGW*`/`MSYS*`/`CYGWIN*` 时停止并告知用户。
3. **不要修改用户已有环境的主版本**。新建 conda 环境，不要往 base 里装。
4. 本项目**不产出图片**（`--suppress_plots` 已写死）。验收时若 `<out-dir>` 下出现 `*.png`，说明装成了旧版或被人改过，停止并报告，不要自己去删图。
5. 全程不要 `sudo`、不要改 shell 全局配置；需要时先问用户。

---

## 1. 环境探测（必做，不要跳过）

```bash
uname -s && uname -m
grep -qi microsoft /proc/version 2>/dev/null && echo "WSL=yes" || echo "WSL=no"
python3 --version
command -v conda || ls -d ~/miniconda3 ~/anaconda3 ~/miniforge3 ~/mambaforge 2>/dev/null
command -v CRISPRessoBatch
command -v git && git --version
df -h . | tail -1
```

判读：

| 观察 | 处理 |
|------|------|
| `Darwin` + `arm64` | macOS Apple Silicon，第 2 节照常 |
| `Darwin` + `x86_64` | macOS Intel，照常 |
| `Linux` + `WSL=yes` | WSL2，照常，但要读第 7 节的 drvfs 部分 |
| `Linux` + `WSL=no` | 原生 Linux，照常 |
| `MINGW*` / `MSYS*` / `CYGWIN*` | Windows 原生 → 停止，要求用户进 WSL |
| 无 conda | 先装 Miniforge：`curl -fsSL https://micro.mamba.pm/api/micromamba/linux-64/latest | tar -xvj bin/micromamba`（macOS 换 `osx-arm64`）或用官方安装脚本；装完重新执行本节 |
| 磁盘可用 < 5 GB | 停止并告知用户（conda 环境约 1 GB，结果目录按样本数增长） |

记录：平台、机器架构、conda 路径、是否已有 CRISPRessoBatch（`doctor` 会再查一次）。

---

## 2. 创建 CRISPResso2 conda 环境

```bash
cd CRISPRessoBatchs
conda env create -f environment.yml        # 首次约 3–15 分钟，视网络而定
conda activate crispresso2_env
CRISPRessoBatch --version
```

非交互 shell（脚本、CI、某些 agent 运行器）里 `conda activate` 不生效，改用：

```bash
source "$(conda info --base)/etc/profile.d/conda.sh"
conda activate crispresso2_env
```

验收判据：

- `CRISPRessoBatch --version` 打印 `2.3.x`（2.3.3 是验证过的版本）。
- 若 stderr 出现 `Matplotlib ... cache` 警告：属于警告不是错误，见第 8 节表末行。
- 失败时先看是不是拉不到 bioconda：`conda config --show channels`，必要时加 `-c conda-forge -c bioconda`。

用户已有可用 CRISPResso2 2.3.x 环境时**不要重建**，直接：

```bash
conda activate <已有环境>
pip install -e .
```

---

## 3. 安装本项目

```bash
pip install -e .
crispressobatchs --version      # 期望: crispressobatchs 2.1.0
command -v crispressobatchs     # 期望在 conda 环境的 bin 下
```

验收判据：

- 版本号与 `src/crispresso_batchs/_version.py` 一致。
- `python -c "import crispresso_batchs; print(crispresso_batchs.__version__)"` 输出同一版本。
- 若 `command -v crispressobatchs` 指向别处（旧环境残留），先 `pip uninstall crispressobatchs` 再重装。

---

## 4. 环境自检

```bash
crispressobatchs doctor --out-dir ~/crispresso_check
```

逐项含义与修法：

| 检查项 | FAIL 时怎么办 |
|--------|----------------|
| Python | 版本 < 3.9：本环境建错了，回到第 2 节重建 |
| pandas / openpyxl | `pip install -e .` 没跑成功，重跑 |
| CRISPRessoBatch | 不在 PATH：当前 shell 没激活环境；`conda activate crispresso2_env` 后重试 |
| Output directory | 目录不可写：换一个 `--out-dir`（不要用 `/mnt/c/...` 之外的系统目录） |
| Matplotlib cache（仅警告） | 不影响正确性；设置 `export MPLCONFIGDIR=$HOME/.cache/matplotlib` 可消除警告并加快启动 |

只有必需项全绿（`All checks passed.` 或 `All required checks passed (...)`）才进入第 5 节；`[WARN]` 不影响继续。连续两次同一项 FAIL → 停止，按第 10 节模板报告。

---

## 5. 跑通 demo（安装是否真的成功，以这里为准）

```bash
python examples/make_demo_data.py                       # 生成合成数据，秒级
crispressobatchs doctor --out-dir examples/demo/out
crispressobatchs batch --mode paired \
  --fq-dir examples/demo/rawdata \
  --batch-amp examples/demo/batch_amp_demo.tsv \
  --out-dir examples/demo/out --threads 4
```

期望输出末尾：`Succeeded: 2, Failed: 0`。接着做一次机器可判定的验收：

```bash
python - <<'PY'
import json, pathlib, pandas as pd
out = pathlib.Path("examples/demo/out")
manifest = json.loads((out / "crispressobatchs_run.json").read_text())
assert manifest["version"] == "2.1.0", manifest["version"]
assert all(t["status"] in {"succeeded", "skipped"} for t in manifest["targets"]), manifest["targets"]
assert not list(out.rglob("*.png")), "plots must not be produced"
xlsx = out / "DEMO_T1" / "CRISPRessoBatch_on_batch" / \
       "CRISPRessoBatch_quantification_of_editing_frequency.xlsx"
df = pd.read_excel(xlsx)
print(df[["Amplicon", "Modified%"]].to_string(index=False))
assert df["Modified%"].max() > 20, "expected ~50% edited reads in the demo"
print("demo batch OK")
PY
```

再验 96 孔板通路（这条最容易在路径/命名上出问题）：

```bash
crispressobatchs pools --batch-arrays examples/demo/pools/batch_arrays_demo.txt \
  --batch-amp examples/demo/batch_amp_demo.tsv \
  --out-dir examples/demo/pools_out --threads 4
head -5 examples/demo/pools_out/fq_is_exists.txt   # 期望 4 个 Yes
cut -f2 examples/demo/pools_out/summary.tsv        # 期望 succeeded / succeeded
```

三条都通过 → 安装完成。失败 → 查第 8 节，不要靠猜。

清理：`python examples/make_demo_data.py --clean`。

---

## 6. 跑用户真实数据

### 6.1 先确认输入（缺一项就停下来问，不要编造）

| 场景 | 必需输入 |
|------|----------|
| 96 孔板 NGS | `batch_arrays.txt`、`batch_amp.xlsx`（或 csv/tsv）、FASTQ 所在目录 |
| 克隆/单端 | `batch_amp` 表、按靶点分好的 FASTQ 目录 |
| 只要碱基转换统计 | `batch_amp` 表、已有结果目录 |

同时问清：配对还是单端、每靶点线程数、是否需要 `baseconvert`。
`batch_arrays` 的 `|` 后靶点名必须与 `batch_amp` 的 `name` 列**逐字一致**（含大小写）。

### 6.2 预检（不改任何文件）

```bash
crispressobatchs <batch|pools> ... --out-dir <out> --dry-run
```

- 打印出的每行都以 `CRISPRessoBatch --amplicon_seq ...` 开头，且包含
  `--suppress_plots --suppress_batch_summary_plots`。
- 命令条数 = 靶点数；`--guide_seq` 里的 guide 与表里一致；多 guide 用逗号连接。
- 出现 `guide(s) not found in amplicon_seq` 警告：先停下问用户（扩增子或 guide 写错了）。

### 6.3 正式运行

```bash
# 96 孔板
crispressobatchs pools --batch-arrays <arrays.txt> --batch-amp <amp.xlsx> \
  --out-dir <out> --threads 12 --jobs 1 2>&1 | tee <out>.run.log

# 克隆/单端
crispressobatchs batch --mode single --fq-dir <fq_dir> --batch-amp <amp.xlsx> \
  --out-dir <out> --use-original-paths --min-aln-score 30 --threads 12
```

并行建议：`--threads 12 --jobs 1` 是默认；机器核数 ≥ 16 时可 `--threads 8 --jobs 2`。
总线程数 ≈ `threads × jobs`，不要超过物理核数，否则 CRISPResso2 会互相抢内存。

长任务放后台并记录日志（示例）：`nohup ... > run.log 2>&1 &`；中断后原命令重跑即可，
已完成靶点会被跳过（判据是 `CRISPRessoBatch_status.json` 的 `percent_complete == 100`）。

### 6.4 验收（缺一项不算成功）

```bash
cat <out>/summary.tsv                        # 每行 status 必须是 succeeded/skipped
python - <<'PY'
import json, pathlib, sys
out = pathlib.Path("<out>")
m = json.loads((out / "crispressobatchs_run.json").read_text())
bad = [t["name"] for t in m["targets"] if t["status"] not in {"succeeded", "skipped"}]
print("failed:", bad)
sys.exit(1 if bad else 0)
PY
ls <out>/*/CRISPRessoBatch_on_batch/CRISPRessoBatch_quantification_of_editing_frequency.xlsx
ls <out>/*/*.png 2>/dev/null        # 必须为空
```

再抽查一个靶点：`CRISPRessoBatch_quantification_of_editing_frequency.xlsx` 的
`Reads_aligned` 不能为 0，`Modified%` 应在实验上说得通；`fq_is_exists.txt`（pools）
中 `No` 的孔位要能解释。

### 6.5 碱基转换统计（可选）

```bash
crispressobatchs baseconvert --batch-amp <amp.xlsx> --batch-results-dir <out> --threads 8
```

产物：`<out>/<target>/ACtN_stat.xlsx`（单 guide 三列；多 guide 两级列名 + `guides` 表）。

---

## 7. 平台差异

### macOS

- 默认用符号链接 stage FASTQ（省磁盘），APFS 正常。
- conda 在 zsh 下需要 `conda init zsh`（或者每条命令前 `eval "$(conda shell.zsh hook)"`）。
- 系统 Python 可能带旧的 `python3`；一律用 conda 环境里的 `python`/`pip`。
- 长任务要防休眠：`caffeinate -i <命令>`。

### WSL2

- **`/mnt/*`（drvfs）不支持符号链接**：工具检测到 WSL 会自动改成复制；也可显式加
  `--copy-fastq`（batch）或去掉 `--symlink-fastq`（pools）。
- 盘符路径是 `/mnt/e/...`，Windows 里的 `E:\...` 要换算；路径大小写敏感，靶点名一致性更严格。
- 内存默认可能只给一半：`~/.wslconfig` 里 `[wsl2] memory=32GB`，改完 `wsl --shutdown`。
- `MPLCONFIGDIR` 建议设到 Linux 侧（`export MPLCONFIGDIR=$HOME/.cache/matplotlib`），
  不要把 matplotlib 缓存写进 `/mnt`。
- 换行符：`batch_arrays.txt` 必须是 LF；从 Windows 记事本另存时选 LF，或用 `dos2unix`。

---

## 8. 故障对照表

| 报错 / 现象 | 原因 | 处理 |
|-------------|------|------|
| `CRISPRessoBatch: command not found` | conda 环境未激活，或 PATH 不含 env/bin | `conda activate crispresso2_env`；非交互 shell 用 `source "$(conda info --base)/etc/profile.d/conda.sh"` |
| `PackagesNotFoundError: crispresso2` | 没走 bioconda 频道 | `conda install -c conda-forge -c bioconda crispresso2=2.3.3` |
| `Matplotlib ... cache` / `~/.matplotlib is not a writable directory` | 家目录只读或缓存路径不可写 | `export MPLCONFIGDIR=$HOME/.cache/matplotlib`；只是警告，不阻断运行 |
| `OSError: [Errno 1] Operation not permitted` / 符号链接失败 | WSL `/mnt` 或 SMB/FAT 盘 | 加 `--copy-fastq`（batch）或不用 `--symlink-fastq`（pools） |
| `Missing required columns in amplicon table: ['amplicon_seq']` | 表头写错/多空格 | 表头必须是 `name`、`amplicon_seq`（`sgRNA` 可选）；改表或另存 csv 后重试 |
| `No usable target rows found` | 表里只有空行或 name 全是 `nan` | 检查第一行是否为表头、name 列是否被合并单元格破坏 |
| `guide ... not found in amplicon`（baseconvert） | guide 不在扩增子内（正反链都没有） | 核对序列与扩增子版本，问用户，不要自己改序列 |
| `guide(s) not found in amplicon_seq`（batch，警告） | 同上，但 batch 不阻断 | 停下来问用户，跑下去只会得到 0% 编辑的假结果 |
| `no FASTQ matched under <dir>` | 目录层级或命名不符 | batch 要求 `<fq-dir>/<靶点名>/...R1.fq.gz`；pools 要求 `<目录名>-R<行>-F<列>.R1.fq.gz` |
| `FASTQ directory not found` / `input directory not found under` | 路径写错或盘没挂载 | `ls` 确认；WSL 先 `mount -t drvfs E: /mnt/e` |
| pools 里大量 `No` | FASTQ 命名与板号/孔号不匹配 | 对照 `fq_is_exists.txt`，检查 `-RX-FY` 与实际文件名 |
| `Alleles_frequency_table.zip not found` | 该样本 CRISPResso 失败或没跑 | 看 `<target>/CRISPRessoBatch.stdout.log` |
| 结果里出现 `*.png` | 装的是旧版（2.0.x）或加回了绘图 | 确认 `crispressobatchs --version` 为 2.1.0，检查 `crispresso.py` 里 `SUPPRESS_PLOT_ARGS` |
| `error: package directory 'src/crispresso_batchs' does not exist` | 不在仓库根目录执行 `pip install -e .` | `cd` 到含 `pyproject.toml` 的目录 |
| 路径含空格/中文导致命令失败 | 未加引号 | 报错命令里给路径加引号；本项目内部已用 `subprocess` 列表传参，不受影响 |
| 跑到一半退出、重跑很慢 | 默认跳过已完成靶点，但 `--force` 会全重跑 | 检查是否误加 `--force` |
| `doctor` 报 Output directory 不可写 | 目录属主或只读挂载 | 换 `--out-dir`，或请用户改权限（不要 `sudo chmod 777`） |

---

## 9. 停止条件（遇到就停，不要自行绕过）

1. 缺 `batch_amp` / `batch_arrays` / FASTQ 目录，或路径无法访问。
2. 用户数据在 Windows 盘但 WSL 未挂载，且用户没给出挂载方案。
3. `doctor` 同一项连续两次 FAIL。
4. 需要 `sudo`、改系统设置、或卸载用户已有 conda 环境。
5. 磁盘可用空间不足预计产出的 2 倍。
6. 真实数据的 `name` 与排版表靶点名对不上，且用户未确认映射规则。
7. 任何要求编造扩增子序列、guide 序列或靶点名的情形——一律拒绝并询问。

---

## 10. 汇报模板

完成后按下面结构回复用户（不要贴整段日志）：

```
安装：conda 环境 <env>（CRISPResso2 <ver>）+ crispressobatchs <ver>，doctor 全绿
自检：demo batch 2/2 成功，pools 2/2 成功，无 png 产物
数据：<N> 个靶点 / <M> 个样本，模式 <pools|batch -m ...>，耗时 <t>
结果：<out>/summary.tsv 全 succeeded；编辑率范围 <a>–<b>%
异常：<有则列出靶点与原因，无则写"无">
下一步建议：<baseconvert / 复跑失败靶点 / 交付路径>
```

给用户的关键路径只写 `<out>/summary.tsv`、`<out>/crispressobatchs_run.json` 和
`<out>/<target>/CRISPRessoBatch_on_batch/CRISPRessoBatch_quantification_of_editing_frequency.xlsx`。