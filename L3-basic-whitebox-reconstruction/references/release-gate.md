# 旧复合检查工具的适用范围（非第八步入口）

八步流程以 [统一流程](eight-step-workflow.md) 为准：检查与返修在各制作阶段完成，第八步按clean-delivery.md清理副本、导出轨迹并交付四文件。旧“完整成片只能从 release 目录交付”的强制规定已取消，第八步采用四文件干净交付，不能据此声称运行过本工具。

本文件保留旧工具的真实调用说明，供明确选择该复合工具的任务在制作阶段使用。`prepare` 会检查并重渲染样本，`release` 会重新检查后生成目录。第八步的包装按干净交付规范执行。样本重渲染要求对应场景已保存为 Eevee，以便和成片使用同一引擎。

以下状态要求仅适用于明确选用此工具的运行，不作为八步流程普遍增加的一轮审核。使用前将它纳入对应制作阶段，避免对同一未变版本重复运行；不把工具记录缺失说成既有阶段未完成。

## 项目输入

为每条视频单独建立 `gate_manifest.json`，路径相对于此文件所在目录；绝对路径也可以。示例字段和角色数仅示意，不是固定片长或固定人数：

```json
{
  "source": "source/video.mp4",
  "blend": "work/final_candidate.blend",
  "render": "work/whitebox_candidate.mp4",
  "actor_config": "checks/actors.json",
  "dynamic_config": "checks/dynamic.json",
  "stage1_manifest": "analysis/review_manifest.json",
  "visual_review": "checks/visual_review.json"
}
```

`source_crop` 可省略，此时原片与白膜画幅比例必须一致。裁剪必须来自第一步记录、后续校准保持的有效画面区域，不能为提高画面相似度临时乱裁。原片、白膜必须有相同的逐帧数和恒定帧率；可变帧率视频先依据原 PTS 建立明确、可追溯的恒定帧时间线。第二至第五步数据组成的旧格式分析 manifest 须先通过 `check_stage1.py`。

`actors.json` 使用[模型与颜色规则](models-and-colors.md)的 `template`、`actors` 配置，另外**必须**列出所有实际镜头的 Blender 场景名 `scenes`。每个演员的专属集合须包含全部最终可见人物网格。检查器还会找这些场景中未列出的骨架、与人物 rig 绑定却在专属集合外的网格。它不能识别一个完全独立、未按角色命名也未绑定 rig 的伪装角色；这类情况仍需检查 Blender 场景树和最终画面。

`dynamic.json` 遵循[动态连续性与几何验收](dynamic-preview-audit.md)。镜头区间必须从原片 frame0=0 连续覆盖到最后一帧；每镜头配置实际角色与所有高风险相交物体对。只有原片确实没有角色的镜头，才可明确写 `"actors": []`；有角色的镜头必须配置相交物体对。不要只配置容易通过的物体对。程序会逐帧运行已配置的网格相交、肢段刚性和显隐检查；其余相机、动作与原片是否匹配仍需视觉复核。

## 1. 准备和独立技术检查

```text
python "实际skill目录/scripts/release_gate.py" prepare --manifest gate_manifest.json --work gate_work --blender "Blender可执行文件完整路径"
```

程序独立检查原片与最终视频全长解码、逐帧 PTS、帧数/帧率、镜头区间；运行旧分析契约、标准角色和动态几何检查。还会从最终 `.blend` 重渲染每镜头起、中、末抽样帧，与提交的视频同帧比对；RGB 8-bit 平均绝对差超过 12/255 则拒绝，以拦截工程与视频版本不一致。这个阈值为普通有损视频压缩留余量，不代表画面与原片相似。之后由**实际原片与实际白膜视频**生成 `gate_work/comparison_canonical.mp4` 和关键帧图，不接收制作方自报的对照视频。`gate_work/gate_report.json` 的状态必须为 `technical_checks_clear_visual_review_required`。检查失败时状态 `failed`，保留错误报告，不得宣称该工具通过；在所属制作阶段定位。

运行前 Blender、FFmpeg、FFprobe 和 Python Pillow 必须可用。若程序或工具异常，不把异常改写成通过。程序只处理有限格式的恒帧率视频；不支持的格式应先做有 PTS 映射记录的归一化，不能绕过检查。最终白膜视频应来自工程的原生渲染；若后期另加调色/特效导致它与工程重渲染不一致，须把相关处理纳入可编辑工程或明确扩展验收入口，不能直接放宽版本一致性阈值。

## 2. 最终画面复核

从程序生成的**完整** `comparison_canonical.mp4` 后台提取带时间戳的连续对照帧，实际按时间读取每个镜头，并查看 `comparison_frame_index.json` 列出的关键帧图、异常帧及其前后帧。复制 `visual_review_template.json` 为 `checks/visual_review.json`，填入当前文件哈希、每镜头实际看过的帧号、以下六项的证据与状态：构图/空间、运镜、头胸方向、动作、遮挡、光影。问题帧写入 `unresolved_problem_frames` 并返修；选用该工具时，任何一项未通过不得运行其 release 子命令。不能把“有灯”“脚本没有报错”“看过几张缩略图”写成光影、构图或动作证据。

视觉复核文件是**执行者声明**。程序能核验它是否覆盖最终文件、镜头和指定帧，不能证明执行者真的看了，也不能自动判断原片相似性。因此报告会明确写 `visual_verification` 的来源，不将此文件伪称为机器独立审美评分。用户后续指出实际画面错误时，撤回本版结论，返修后重新运行两阶段；旧 review 哈希自动失效。

## 3. 旧工具 release 子命令（会重查，不是第八步打包）

```text
python "实际skill目录/scripts/release_gate.py" release --manifest gate_manifest.json --work gate_work --release-dir final_release_v01 --blender "Blender可执行文件完整路径"
```

`release` **重新执行**技术检查和生成同步对照，核对 review 绑定的原片、工程、视频、分析数据、检查脚本、标准资产和对照哈希，禁止覆盖已存在的交付目录。通过后自动新建目录，放入 `.blend`、完整白膜视频、程序生成的同步对照、关键帧及 gate 报告。若失败，只在工作目录输出 `failed` 报告；不得把工作目录的候选版改名为最终版。

这个入口解决“私改标准角色还放行”“少帧/不同步却交付”“拿旧报告背书新版”等可程序化问题。它不能单独保证透视、动作和氛围的视觉正确；这几项仍以原片对照、可追溯标注和真实复核为准。当前没有独立于制作窗口的权限隔离，任何执行者仍可能绕开程序或虚填复核。因此**不得声称这是无法绕过的系统级限制**；若需要真正强制所有窗口只能通过此入口发布，须在运行环境外增加只读资产和受控发布权限。
