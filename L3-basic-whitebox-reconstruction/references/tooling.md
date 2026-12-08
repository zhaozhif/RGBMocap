# 本包工具与环境

本目录可独立复制；规则、标准角色资产、校准与检查脚本均在包内。其他视频复刻 skill 可以提供补充方法，但不是本包运行的前置条件，也不能覆盖 `SKILL.md` 的范围与验收要求。

## 后台通道

优先使用已连接的Blender MCP操作正确的目标工程；按其实际工具描述调用，不预设服务方法名。MCP不可用时切换Blender后台命令行/bpy。FFprobe/FFmpeg后台处理视频，图像工具直接查看原片和白模帧。不以QuickTime、前台窗口或鼠标权限为前置条件。详见 [逐步后台操作](background-execution.md)。

## 环境准备与恢复

执行入口见 [SKILL.md](../SKILL.md)。参数路径按启动时的工作目录解析，原片建议传绝对路径。成功时记录末行 JSON 中的工具绝对路径。新开的 shell 不会继承准备脚本的 PATH；调用 FFmpeg、FFprobe 和 Blender 时直接使用这些路径。需要让子脚本按名称调用时，把相应可执行文件所在目录放到该子进程的 PATH 前面。

| 任务 | 自动准备和验证 |
|---|---|
| 截图 | 启动 Blender，打开包内 limbed.blend 并核实骨架，用 Pillow 实际解码截图。 |
| 视频 | 在角色检查之外，同时定位 FFmpeg、FFprobe 和 Pillow，读取原片视频流、解码首帧，并运行包内三帧渲染、编码和比对的烟雾测试。 |
| 可选分析 | `--fit` 检查 NumPy、SciPy；`--track` 检查 NumPy、OpenCV；两项可同时启用。 |

**来源及位置。** 缺少可用 Python 时，启动器通过 [Astral uv](https://docs.astral.sh/uv/getting-started/installation/) 获取受管理的 Python。缺少模块时，在用户专用虚拟环境从 PyPI 安装。Blender 优先查 PATH、平台安装目录和已有缓存；缺失时从 [Blender 官方发布目录](https://download.blender.org/release/Blender5.2/) 下载 5.2.1，核对包内记录的官方 SHA-256，解包至用户缓存。已提供 macOS Apple Silicon、Windows x64/ARM64、Linux x64 下载映射。FFmpeg、FFprobe 缺失时，使用 [micromamba 官方分发](https://mamba.readthedocs.io/en/latest/installation/micromamba-installation.html) 从 conda-forge 安装到专用环境。默认缓存为用户目录下的 `.cache/basic-whitebox`。可设置 `WHITEBOX_CACHE` 指向有写权限且空间足够的绝对路径，或通过 `WHITEBOX_BLENDER` 指定可执行文件。

**失败由 Agent 接手。** 输入文件路径错误时先定位用户给的原文件。下载中断时保留错误和日志，检查网络、空间和代理，修复可恢复问题后重试。现有 Blender 无法打开资产或烟雾测试报告版本不兼容时，采用对应系统的官方兼容版本，设置 `WHITEBOX_BLENDER` 再验。若本机架构无内置 Blender 下载映射，先查系统签名软件仓库或官方历史发布中有无支持该架构的版本，然后加载模型并跑自检。遇到系统 Python 缺少 venv/ensurepip，可用 uv 管理的 Python 3.12 重跑。若 micromamba 的网络源不可达，可使用现有 Homebrew、WinGet 或系统发行版仓库安装 FFmpeg，确认 FFmpeg 与 FFprobe 同时可运行后重试。优先用户目录安装，确实需要交互授权时才请用户处理。宿主不支持的图像读取、命令执行和独立子 Agent 能力由宿主提供，与软件依赖分别检查。

## 本包入口

- [ExMR 分镜动捕调度](../scripts/run_exmr_mocap.py) 与 [ExMR → L3 骨架重定向](../scripts/retarget_exmr_to_l3.py)：复用本机 `RGBMocap_clone`（默认 `D:\code\python\huludao\白膜\ExMR\RGBMocap_clone`，可用 `--mocap-root` 或 `WHITEBOX_EXMR_ROOT` 指定）后台无头运行分镜切片、单镜头离线合并追踪、跨镜头身份对齐与 ExMR 全身/五指动捕，并统一烘焙至 `assets/models/L3.blend`（48 骨）。详细流程见[ExMR 分镜动捕与重定向管线](exmr-mocap-pipeline.md)。
- [分析数据检查](../scripts/check_stage1.py)、[背景地标拟合](../scripts/fit_background.py)、[椭圆结构辅助校准](../scripts/refine_structure.py)、[头胸区域辅助跟踪](../scripts/track_regions.py)：用法与适用范围见[第二至第五步数据契约](stage1-contract.md)。先核对原片画幅、PTS 和帧号；可用 FFmpeg 从实际原片提取所需帧，不能把别的影片观察数据复用到本片。
- [标准角色检查](../scripts/audit_standard_actor.py)：使用包内原始 `.blend` 作基准，检查最终场景的全部已配置角色。
- [动态逐帧检查](../scripts/audit_dynamic_blend.py)：对实际 `.blend` 检查已配置的运动、刚性和网格相交；配置与限制见[动态验收](dynamic-preview-audit.md)。
- [旧复合检查工具](../scripts/release_gate.py)：使用本包自身脚本从原片与渲染生成同步对照、重渲染样本、核对帧数与工程版本。仅在明确选用时按[适用范围](release-gate.md)于制作阶段运行；不是第八步打包入口。常规各步调用见[工具及数据交接](stage-tools.md)。

## 安装与迁移

将整个 `L3-basic-whitebox-reconstruction` 文件夹放到目标 skills 目录，保留 `SKILL.md`、`agents/`、`assets/`（含内置 `assets/models/L3.blend`）、`references/`、`scripts/` 和 `tests/` 的相对位置；不要只复制 `SKILL.md`。路径以目标机器的实际安装目录为准。重新打开会话后确认它出现在可用技能中。

完整视频的准备入口已包含 Eevee 渲染及视频烟雾测试。通过后仍须按制作流程检查本片的构图、动作、运镜与最终输出。
