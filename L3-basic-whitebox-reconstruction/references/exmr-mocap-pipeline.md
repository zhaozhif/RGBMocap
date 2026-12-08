# L3 ExMR 分镜视频动捕与骨架重定向管线

本规范用于将本地 `RGBMocap_clone`（默认 `D:\code\python\huludao\白膜\ExMR\RGBMocap_clone`，可通过 `--mocap-root` 或环境变量 `WHITEBOX_EXMR_ROOT` 覆盖）集成到 L3 进阶白膜的第 4–6 步，解决复杂动作（打斗、舞蹈、跳跃、快速手势、多人交互等）纯靠视觉手摆关键帧导致的动作僵硬、幅度不足或后段静止问题，同时根治跨切镜/遮挡引起的人物追踪裂变。

---

## 核心设计原则

1. **先分镜、再逐镜头动捕（严禁把含多次切镜的整片直接喂给 ExMR）**：
   - ExMR 的 `SimpleVO` 相机旋转估计和全局轨迹求解均假设输入为连续单镜头；跨切镜直接跑会导致追踪器断轨裂变和空间瞬移。
   - [run_exmr_mocap.py](../scripts/run_exmr_mocap.py) 自动用 HSV 直方图 + LAB 帧差检测硬切点（也可传入第 1 步人工复核后的 `--shots-json`），逐镜头切片并自动为 `< 8` 帧的极短切镜在推理期补齐尾帧、导出时精确裁回原帧数。
2. **镜头内离线轨迹合并 + 镜头间缩略图复核（杜绝“1 人变 6 人”）**：
   - 单镜头内使用 `RGBMocap_clone` 增强版 `person_tracking.py`（开启 BoT-SORT `sparseOptFlow` 运动补偿 + 修复 `competing_color` + 离线多帧均值 OSNet 特征与时间不重叠约束全局合并；支持 `--max-actors K` 过滤背景路人并强制收敛到前景核心演员）。
   - 镜头间由 [run_exmr_mocap.py](../scripts/run_exmr_mocap.py) 自动进行 1-to-1 匈牙利匹配并生成可视化拼图 `actor_identity_sheet.png` 和 `actor_map.json`。
   - **重要解耦**：ExMR 推理按 `(shot, local_person)` 缓存；如审核 `actor_identity_sheet.png` 发现某个反打/遮挡镜头的角色编号互换，**只需改 `actor_map.json` 中该镜头的映射，2 秒重跑重定向脚本即可，无需重跑 GPU 动捕**。
3. **100% 遵守 L3 骨架与网格契约**：
   - [retarget_exmr_to_l3.py](../scripts/retarget_exmr_to_l3.py) 为每名全局演员只实例化**唯一一套**包内未修改的 [L3.blend](../assets/models/L3.blend)（`3397v / 3314p`、`48` 骨含 30 根五指骨骼、2 独立材质槽、遵循 `验收原则.md` 语义配色）。
   - 采用严格的 **Rest Pose 世界空间共轭换算**（$R_{\text{basis}}[j] = B_j^T R_{\text{arm,delta}}[j] B_j$）与精确 MANO/SMPL-X 五指序号映射（Index/Middle/Pinky/Ring/Thumb），彻底规避左右腿骨轴滚转不一致及手指翻转问题。
   - 同一角色跨全部镜头的动作烘焙进其**唯一的 Action**，切镜前帧自动设为 `CONSTANT` 插值杜绝跨切镜拉丝瞬移；未出场帧将角色移至相机后方安全停靠区，避免 `hide_render` 闪现警告。
   - 动捕缓存仅放工作目录，不进入第 8 步五文件干净交付目录；`.blend` 必须通过 [audit_custom_rig.py](../scripts/audit_custom_rig.py) 和 [audit_dynamic_blend.py](../scripts/audit_dynamic_blend.py)（含防静止/防冻结检测）。

---

## 标准后台执行命令

### 阶段 A：分镜追踪与跨镜头认人（推荐先跑 `--discover-only` 复核人数与身份）

```powershell
& "D:\code\python\huludao\白膜\ExMR\RGBMocap_clone\runtime\python.exe" `
  "<SKILL_ROOT>\scripts\run_exmr_mocap.py" `
  --source "<原片绝对路径>" `
  --work "<工作目录>\mocap_work" `
  --max-actors <本片前景核心人数，如 1 或 2> `
  --discover-only
```

运行后直接读取 `<工作目录>\mocap_work\actor_identity_sheet.png` 和 `shots.json`：
- 核对切点是否与原片完全一致（若有偏差可手工修正 `shots.json` 并传 `--shots-json`）；
- 核对每行（`Actor_01`, `Actor_02`, ...）在各列镜头中是否为同一演员（若某镜头左右互换，直接修改 `actor_map.json` 并传 `--actor-map`）。

### 阶段 B：无头批量 ExMR 动捕与导出纯 NumPy 载荷

```powershell
& "D:\code\python\huludao\白膜\ExMR\RGBMocap_clone\runtime\python.exe" `
  "<SKILL_ROOT>\scripts\run_exmr_mocap.py" `
  --source "<原片绝对路径>" `
  --work "<工作目录>\mocap_work" `
  --max-actors <人数> `
  --skip-discover `
  --shots-json "<工作目录>\mocap_work\shots.json" `
  --actor-map "<工作目录>\mocap_work\actor_map.json"
```

该步骤通过单次常驻 `exmr_batch` 会话完成全部 `(镜头 × 演员)` 的 Sapiens2 + SAM3D + HaMeR 五指 + ExMR 推理（每阶段模型仅加载一次），并产出 `<工作目录>\mocap_work\mocap_manifest.json` 与逐段 `l3_motion.npz`。

### 阶段 C：重定向烘焙到 `L3.blend`（可注入已有场景工程或新建工程）

```powershell
& "D:\Blender\blender.exe" -b --factory-startup --python-exit-code 10 `
  --python "<SKILL_ROOT>\scripts\retarget_exmr_to_l3.py" -- `
  --manifest "<工作目录>\mocap_work\mocap_manifest.json" `
  --actor-map "<工作目录>\mocap_work\actor_map.json" `
  --out "<工作目录>\l3_mocap_base.blend" `
  --space incam_vo `
  --setup-stage
```

常用参数说明：
- `--base-blend <第3步场景工程.blend>`：将动捕角色直接注入已建好的大体块空间工程（搭配 `--skip-camera` 可保留已锁定相机，或去掉 `--skip-camera` 沿用 ExMR SimpleVO 相机）；
- `--space incam_vo`（默认）：保留 SimpleVO 相机水平摇移/俯仰（自动滤除无背景纹理特写导致的光学轴滚转歪斜），并保持 100% 像素级精确重投影；若纯固定机位可改用 `--space incam`；
- 自动防穿模与防重复重影（默认开启，可用 `--no-resolve-collisions` 关闭）：烘焙前先按同镜头 2D 框 IoU / 包含率与 3D 骨盆重合度自动拦截“重复包住同一具躯干”的克隆轨迹；烘焙后逐镜头锁定稳定的前后景顺序并对多人网格运行真实 Blender `BVHTree` 检测，沿相机视线深度施加平滑包络微调以消除双人穿模且避免前后景中途互换闪烁；
- `--finger-scale 0.80`：缩放 SMPL-X 手指弯曲幅度以匹配 `L3.blend` 略微自然弯曲的手指静止姿态（握拳特写可调至 `0.95`）。

### 阶段 D：快速 Eevee 渲染与上下同步对比视频生成

```powershell
& "D:\code\python\huludao\白膜\ExMR\RGBMocap_clone\runtime\python.exe" `
  "<SKILL_ROOT>\scripts\render_l3_comparison.py" `
  --blend "<工作目录>\l3_scene.blend" `
  --source "<原片绝对路径>" `
  --out-dir "<工作目录>\render_out" `
  --name "<作品名称>"
```

自动以 `BLENDER_EEVEE` 渲染全帧，按 `验收原则.md` 参数（`26 Mbps CBR`、原片帧率 CFR、对比视频保留 `48 kHz / 320 kbps` AAC 同步音轨）生成独立白膜 MP4、上下同步对比 MP4 及 `comparison_contact_sheet.png` 供逐镜头视觉核查。

---

## 重定向后的必做精修与验收（衔接第 5–7 步）

动捕重定向提供逐帧高还原度的全身及五指动作基线，**不能直接跳过视觉对比与场景/穿模精修**：
1. 运行 [audit_custom_rig.py](../scripts/audit_custom_rig.py) 核验全部演员满足 `3397v / 3314p`、`48` 骨、独立语义配色、`issues == []`；
2. 补齐与原片空间关系对应的关键背景/前景/地面/道具大体块（按 `验收原则.md` 赋予语义颜色），调整角色与地面/道具接触及双人相对深度消除 BVH 穿模；
3. 运行 [audit_dynamic_blend.py](../scripts/audit_dynamic_blend.py)（在 actor 配置中可设 `"min_limb_deg_mean": 0.3` 启用防冻结检查），确认无穿模、无刚性形变、无动作冻结；
4. 用 Eevee 渲染上下对比关键帧及完整同步对比视频，逐镜头视觉核对切点、朝向、遮挡与动作同步度后再按第 8 步做五文件干净交付。
