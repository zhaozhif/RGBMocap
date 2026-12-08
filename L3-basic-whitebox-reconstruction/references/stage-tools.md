# 八步工具调用与数据交接

这是执行清单，不表示这些命令已经在新片上执行。使用当前安装路径与项目配置；不得把本片脚本的硬编码帧号、坐标和目录复制为通用参数。旧脚本名中的 stage1 不等于新流程第一步。

## 执行方式

每步具体操作按 [后台执行规范](background-execution.md)。Blender调用优先MCP，其次后台命令行/bpy；视觉直接读取图片文件。这里的“查看”“连续检查”均不要求桌面前台。

## 每步调用与输出

| 步骤 | 调用时机与工具 | 输入 → 输出 | 判断责任/限制 |
|---|---|---|---|
| 1 | FFprobe；FFmpeg后台抽帧；图像读取工具 | 原片 → 基础信息、镜头起止、角色身份清单 | 抽帧覆盖全片并实际查看，疑点加密；工具不自动证明角色计数正确 |
| 2–3 | 可选 observe_motion.py、原片连续帧、Blender 占位预演 | 动作事件与参照地标 → 相机视图和俯视路线 | 输入格式与失跟处理见 [动作与空间关系](motion-relations.md) |
| 2 | FFmpeg；Python/NumPy/SciPy；可选 fit_background.py | 已确认静态地标、多帧 uv、相机初值 → 相机候选、投影误差 | 人工选静态证据，拒绝水、布、火焰；算法成功不等于构图正确 |
| 2 | Python 图表/JSON；Blender MCP或后台bpy | 三维平滑位置/旋转及时间 → XY/XZ 两图、运动说明、可导入相机 | 两图同源；相机跟随烘焙，避免后续自动改运镜 |
| 3 | Blender MCP或后台bpy、Eevee、Python/HTML | 相机、场景依据 → 大体块工程、布局、同帧对比 | 从实际工程的相机渲染结构图 |
| 4 | 图像查看；Python/SVG/HTML；可选 track_regions.py；**本机有 ExMR 时运行 `run_exmr_mocap.py --discover-only`** | 原片及关键帧 → 完整人物观察、分镜切点 `shots.json`、跨镜头认人 `actor_map.json` / `actor_identity_sheet.png` | 光流只跟区域；ExMR 动捕模式须先看缩略图确认跨镜头身份未互换；调用全新审核子智能体 |
| 5 | Blender MCP或后台bpy；标准资产；**`run_exmr_mocap.py` + `retarget_exmr_to_l3.py`（默认动捕打底）**或整链求解/BVH；`audit_custom_rig.py` | 空间工程、第4步数据与 `mocap_manifest.json` → 唯一 `L3.blend` 48骨全身+五指动作基线、实际截图、检查记录 | 动捕打底后仍须核对姿态投影、地面接触与穿模；`audit_custom_rig.py` 不替代原片视觉审核；调用全新审核 |
| 6 | Blender 动画/矩阵求值；`audit_dynamic_blend.py`（含防冻结统计）、`audit_relations.py`；项目锁定脚本；FFmpeg/连续帧图像读取 | 第5步基线及动作事件 → 连续精修工程/视频、零穿模与非冻结检查记录 | 项目锁定脚本必须将差异纳入结果；若四肢角速度均值近零须判冻结返修；全新审核关键帧和连续片段 |
| 7 | Blender 灯光与 Eevee 渲染、FFmpeg/FFprobe、连续帧图像读取、锁定比较 | 连续工程 → 最终光影工程/视频/对比及灯光记录 | 先关键帧再连续效果，核对保存工程中的渲染引擎；技术和视觉在本阶段完成 |
| 8 | Blender MCP或后台bpy清理副本与逐帧导出，Python JSON/复制 | 已确定工程与视频 → 干净工程、成片、同步对比、完整轨迹JSON | 按clean-delivery.md核对清理/导出一致性；无过程文件，无新制作审核 |

## 开工工具准备

需要 Blender、Python、FFmpeg、FFprobe；生成图示用 Pillow。NumPy/SciPy 仅在数值拟合时需要，OpenCV 仅在区域跟踪时需要。`bpy` 属于 Blender 的 Python。先确认当前机器路径和依赖，详见 [工具环境](tooling.md)。不要每次包装交付都重跑环境测试。

命令中的原片路径、帧号、配置及输出目录均须替换。输出路径使用新候选目录，不覆盖锁定基线。

```text
ffprobe -v error -show_streams -show_format -of json "原片.mp4"
ffmpeg -i "原片.mp4" -vf "select=eq(n\,90)" -frames:v 1 "原帧90.png"
python "skill/scripts/fit_background.py" --input "背景拟合输入.json" --out "相机拟合结果.json"
python "skill/scripts/track_regions.py" --observations "人工锚点.json" --frames "统一尺寸帧目录" --out "区域跟踪.json" --frame-count 实际帧数
blender -b "候选.blend" --python-exit-code 10 --python "项目制作脚本.py"
blender -b "候选.blend" --python-exit-code 10 --python "skill/scripts/audit_standard_actor.py" -- --config "角色契约.json" --out "角色检查.json"
blender -b "候选.blend" --python-exit-code 10 --python "skill/scripts/audit_dynamic_blend.py" -- --config "动态配置.json" --out "动态检查.json"
```

`fit_background.py` 的输入必须符合脚本 schema；先读 `--help` 和 [校准契约](stage1-contract.md)，不凭文件名拼字段。`refine_structure.py` 只用于确有椭圆/圆形结构的候选。`check_joint_contract.py` 检查导出的关节连接契约，不直接替代 `.blend` 视觉检查。`check_stage1.py` 接受完整旧分析 manifest，不用于拦截只有基础信息的第一步；按第二至第五步数据齐备程度选用。

制作和检查命令必须记录真实返回状态，Blender 使用 `--python-exit-code`；不能只有命令文本没有执行结果。本次文档更新不运行上述制作命令。

## 数据交接最小语义

可以复用现有文件名，不强制改名；以下字段不能丢失。

- 公共：source、shot_id、frame0/time/PTS、Blender 帧偏移、版本/文件哈希、来源证据、observed/inferred/unknown、实际检查范围。
- 1→2：宽高/像素比/有效画面、时间轴、镜头起止、角色清单。
- 2→3：坐标与单位、位置、旋转及四元数分量顺序、焦距/sensor 或正交尺度、插值、静态地标、平滑区间、候选状态；每镜头 XY/XZ 图。
- 3→4/5：主要物体 transform/尺寸或引用工程、支撑和遮挡、推断原因、锁定相机及布局版本。
- 4→5：帧×角色×部位覆盖表；可见性和判断确定性分列；头胸正背侧、肩胯、双臂腿、接触/道具事件；证据帧、标注与三维假设对应；独立审核问题状态。
- 5→6：模板及 actor_id/集合/颜色；全关键帧根节点和姿态骨骼矩阵、坐标空间、固定肢长；允许修改范围、原片对应截图、已校正基线和审核记录。
- 6→7：全部连续动作曲线/逐帧求值与事件时间、关键姿态锁定结果、连续预览、实际观察范围、人体和遮挡问题记录。
- 7→8：确定的工程、视频、同步对照、关键帧、参数/问题/审核记录清单；原有相对目录依赖、版本与既有状态。第七步完成路径与输出对应准备，第八步按四文件干净交付规范处理副本与轨迹，不重做制作质量审核。

关键帧数量按本片动作决定；插值得到的逐帧数不是人工观察次数。人体数据须保留固定骨架的局部/世界变换关系，不能把屏幕箭头当骨骼欧拉角。

## 子智能体实际调用

第四、五、六步分别在候选版本稳定后调用：

```text
collaboration.spawn_agent({
  task_name: "stage4_fresh_review",  // 每阶段使用新的名称和新的智能体
  fork_turns: "none",
  message: "本阶段审核任务、原片及候选绝对路径、帧清单、actor_id、版本、范围、逐项审查要求；只读；收齐问题后统一返回。"
})
```

第五、六步分别使用新审核者。没有显式要求时不覆盖模型设置。不要把完整制作聊天或自报通过结论塞进 message。用返回记录核实实际覆盖范围；主执行者汇总后修改，再让审核者复核实际更新版本。工具不可用就记录独立审核未完成，不假冒调用。第七步按用户是否要求独立审核执行；第八步不调用。

## 工具能力与流程规则的边界

`release_gate.py` 是保留的旧式复合工具，`prepare` 与 `release` 都会进行检查，后者还重跑检查并新建目录；它不是“只打包”工具。本八步默认不在第八步调用它。若明确选择该工具辅助核验，只能安排在相应制作阶段结束前，按 [旧工具适用范围](release-gate.md) 执行。没有运行就不宣称 gate 通过。

项目自定义姿态、锁定和灯光脚本并非已包含在 skill 的通用执行器。新项目必须根据当前对象、骨轴、时间轴和授权范围配置；不能因为旧项目能运行就直接重放旧脚本。规则更新本身不会改变现有检查脚本行为。
