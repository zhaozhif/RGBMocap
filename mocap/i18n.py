"""Simplified Chinese localization for the Qt interface.

The upstream project hard-codes English UI text in many modules.  Rather
than touching every call site, this module keeps a single EN -> ZH table and
applies it to widgets at runtime.  Painted text (viewport overlays, timeline
rows) calls ``tr()`` directly.
"""
from __future__ import annotations

import re

from PySide6.QtCore import QEvent, QLibraryInfo, QObject, QTimer, QTranslator
from PySide6.QtWidgets import (
    QAbstractButton,
    QAbstractSpinBox,
    QApplication,
    QComboBox,
    QGroupBox,
    QLabel,
    QLineEdit,
    QListWidget,
    QMenu,
    QMenuBar,
    QTabWidget,
    QWidget,
)

_CJK = re.compile(r"[\u3400-\u9fff]")

# Painted / label text that stays English in the source.
ZH: dict[str, str] = {
    # Workspace shell
    "Motion Workspace   |": "运动工作区   |",
    "Open a video or drop it into the workspace": "打开视频或将视频拖入工作区",
    "Movie Clip": "视频片段",
    "No clip loaded": "未加载片段",
    "Clip: no video": "片段：无视频",
    "Overlays": "叠加显示",
    "3D Viewport": "3D 视口",
    "Bone Overlay": "骨骼叠加",
    "Face Overlay": "面部叠加",
    "Frame All": "全部适配",
    "Fit all visible people in the 3D view.": "在 3D 视图中适配所有可见人物。",
    "Follow Actor": "跟随人物",
    "Timeline": "时间轴",
    "Timeline Help": "时间轴帮助",
    "Show how to seek, trim and edit contact timings.": "说明如何定位、裁剪和编辑接触时间。",
    "Current playback time / clip duration, in seconds.": "当前播放时间 / 片段时长（秒）。",
    "Change preview playback speed. Exported timing stays unchanged.": "调整预览播放速度。导出时序不变。",
    "Reset Locks": "重置锁定",
    "Fit the full clip in the timeline.": "在时间轴中显示完整片段。",
    "Reset Trim": "重置裁剪",
    "Ready. Open a video or a project.": "就绪。打开视频或项目。",
    "Console": "控制台",
    "Show or hide processing details and error messages.": "显示或隐藏处理详情和错误信息。",
    "People": "人物",
    "Stream": "串流",
    "Find person": "查找人物",
    "Default": "默认",
    # View controls
    "Perspective": "透视",
    "Front": "前视图",
    "Back": "后视图",
    "Right": "右视图",
    "Left": "左视图",
    "Top": "顶视图",
    "Bottom": "底视图",
    "Camera Preview": "相机预览",
    "Floor Grid": "地面网格",
    "Correction Floor": "校正地面",
    "Motion Path": "运动轨迹",
    "Lock": "锁定",
    "Name": "名称",
    "Camera": "相机",
    "Choose a viewing direction. This changes the camera, not the motion.": "选择观察方向。只改变视角相机，不改变动作。",
    "Show tracked people, detected points and the reconstructed skeleton projected through the saved camera over the video. Display only.":
        "在视频上显示通过已保存相机投影的已追踪人物、检测点和重建骨架。仅用于显示。",
    "Show the skeleton used for FBX export over the motion mesh. Display only.":
        "在动作网格上显示用于 FBX 导出的骨架。仅用于显示。",
    "Show tracked facial landmarks on the motion mesh. Display only.":
        "在动作网格上显示已追踪的面部特征点。仅用于显示。",
    "Move the viewing camera with the person during playback. Does not change the animation.":
        "播放时让视角相机跟随人物。不会改变动画。",
    "Show active foot and hand contacts as colored discs. Colors match the timeline. Display only; does not enable correction.":
        "以彩色圆盘显示激活的脚部和手部接触。颜色与时间轴一致。仅用于显示，不会启用校正。",
    "Show the reference grid at height zero. Does not change ground contact.":
        "显示高度为零的参考网格。不会改变地面接触。",
    "Show the correction floor height as an orange plane. Display only.":
        "以橙色平面显示校正地面高度。仅用于显示。",
    "Show the path followed by the person.": "显示人物经过的路径。",
    "Show each person's name above their mesh. Rename people by right-clicking the People list. Display only.":
        "在每个人物网格上方显示名称。右键点击人物列表可重命名。仅用于显示。",
    "Show saved camera frustums and available camera motion. Display only; does not estimate or refit cameras.":
        "显示已保存的相机视锥和可用相机运动。仅用于显示，不会估计或重新拟合相机。",
    # Transport
    "First Frame (Home)": "第一帧 (Home)",
    "Previous Frame (Left Arrow)": "上一帧 (左方向键)",
    "Next Frame (Right Arrow)": "下一帧 (右方向键)",
    "Last Frame (End)": "最后一帧 (End)",
    "Enter a frame number to jump to it. The first frame is 1.": "输入帧号跳转。第一帧为 1。",
    # AI model sidebar
    "AI Motion Model": "AI 动作模型",
    "HTD Refine": "HTD 细化",
    "? Model Guide": "? 模型指南",
    "FlowHMR Settings": "FlowHMR 设置",
    "Fast SAM": "Fast SAM",
    "Fast SAM Acceleration": "Fast SAM 加速",
    "Adaptive Batching": "自适应批处理",
    "GPU Hand Crops": "GPU 手部裁剪",
    "4-Frame Hand Sampling": "4 帧手部采样",
    "HaMeR Finger Refinement": "HaMeR 手指细化",
    "Refine Camera Rotation": "细化相机旋转",
    "Native SMPL-H body and hands": "原生 SMPL-H 身体与手部",
    "ExMR Settings": "ExMR 设置",
    "Static Camera": "静态相机",
    "Moving Camera / SimpleVO": "移动相机 / SimpleVO",
    "Smooth Motion": "平滑动作",
    "Camera / Sampling": "相机 / 采样",
    "Moving / Unknown - Auto": "移动 / 未知 - 自动",
    "Every Frame": "每帧",
    "Every 2 Frames": "每 2 帧",
    "Every 5 Frames": "每 5 帧",
    "Every 10 Frames": "每 10 帧",
    "Every 30 Frames": "每 30 帧",
    "Restore automatic foot and hand contact timings for this person. Click Apply Correction to update the motion.":
        "恢复此人物自动的脚部和手部接触时间。点击“应用校正”更新动作。",
    "Restore the full clip for playback and reconstruction": "恢复完整片段用于播放和重建",
    "Choose the AI model used to create motion. Open Model Guide for a comparison.":
        "选择用于生成动作的 AI 模型。打开模型指南进行对比。",
    "GVHMR: body tracking with optional hand and foot refinement. Sometimes better for unusual poses such as backflips in our subjective tests.":
        "GVHMR：身体追踪，可选手部和脚部细化。在我们的主观测试中，对后空翻等不常见姿势有时表现更好。",
    "Improve body motion consistency over time. Uses a saved result when available; otherwise run Reconstruct 3D.":
        "提升身体动作在时间上的一致性。有已保存结果时会复用；否则请运行“重建 3D”。",
    "Improve foot angles using foot keypoints, after HTD if enabled. This does not lock feet to the floor. Run Reconstruct 3D if no saved result is available.":
        "在启用 HTD 时于其后使用脚部关键点改进脚部角度。这不会把脚锁定到地面。没有已保存结果时请运行“重建 3D”。",
    "Add finger tracking to GVHMR without changing body or wrist motion. Requires HandFlow and MANO files in Model Manager. Run Reconstruct 3D if no saved result is available.":
        "为 GVHMR 增加手指追踪，不改变身体或手腕动作。需要在模型管理器中准备 HandFlow 和 MANO 文件。没有已保存结果时请运行“重建 3D”。",
    "Compare motion quality, finger support, speed and memory use.": "对比动作质量、手指支持、速度和内存占用。",
    "Speed up image processing with the same model files. Small differences in motion and automatic contacts are possible. Applies next time you run Reconstruct 3D.":
        "使用相同模型文件加速图像处理。动作和自动接触可能出现细微差异。下次运行“重建 3D”时生效。",
    "Use HaMeR for more accurate finger tracking with every-frame hand inference and ExMR crop/rotation smoothing. Accuracy varies; jitter can remain. Slower and uses additional VRAM. Keeps FlowHMR body, wrists and movement. Requires HaMeR and MANO files. Automatically enables Fast SAM and 4-Frame Hand Sampling. Applies on Reconstruct 3D.":
        "使用 HaMeR 获得更准确的手指追踪，逐帧进行手部推理，并结合 ExMR 裁剪/旋转平滑。准确度因情况而异，抖动可能仍然存在。速度更慢，并占用更多显存。保留 FlowHMR 的身体、手腕和位移。需要 HaMeR 和 MANO 文件。会自动启用 Fast SAM 和 4 帧手部采样。在“重建 3D”时生效。",
    "Choose Static Camera only if the camera stays still without zooming. Otherwise start with Moving / Unknown - Auto. Frame intervals control camera analysis only; shorter intervals use more memory. Applies on Reconstruct 3D.":
        "仅当相机保持静止且不缩放时选择“静态相机”。否则请先使用“移动 / 未知 - 自动”。帧间隔只控制相机分析；更短的间隔占用更多内存。在“重建 3D”时生效。",
    "FlowHMR: body and finger tracking. Slow, with the best overall motion quality in our subjective tests.":
        "FlowHMR：身体和手指追踪。速度较慢，但在我们的主观测试中整体动作质量最好。",
    "Choose Static Camera if the camera stays still without zooming. Choose Moving Camera if it moves. Applies next time you run Reconstruct 3D.":
        "若相机保持静止且不缩放，请选择“静态相机”；若相机会移动，请选择“移动相机”。下次运行“重建 3D”时生效。",
    "Reduce small changes between frames for smoother motion. Turn off to keep the unsmoothed result. Applies next time you run Reconstruct 3D.":
        "减少帧间的小幅变化，使动作更平滑。关闭可保留未平滑结果。下次运行“重建 3D”时生效。",
    "ExMR: body and finger tracking. Generally fast, with good motion quality in our subjective tests.":
        "ExMR：身体和手指追踪。通常较快，在我们的主观测试中动作质量良好。",
    # Motion correction
    "Motion Correction": "动作校正",
    "Enable Correction": "启用校正",
    "Only checked contact types are corrected.": "仅校正勾选的接触类型。",
    "Use contact correction to reduce sliding. Off shows the uncorrected result. Click Apply Correction after changing settings or contact timings.":
        "使用接触校正减少滑动。关闭时显示未校正结果。修改设置或接触时间后请点击“应用校正”。",
    "Correction Mode": "校正模式",
    "Flat Ground uses one floor height. Multi Level keeps each contact at its inferred height for stairs or slopes. It does not reconstruct the surfaces. Apply Correction to update.":
        "“平地”使用单一地面高度。“多层”让每个接触保持其推断高度，适用于楼梯或斜坡。它不会重建表面。请点击“应用校正”更新。",
    "Foot": "脚部",
    "Hand": "手部",
    "Reduce foot sliding during ground contact. Click Apply Correction to update. Turning this off keeps your saved contact timings.":
        "减少脚部在地面接触时的滑动。点击“应用校正”更新。关闭此项会保留你保存的接触时间。",
    "Reduce hand sliding when resting on a floor or table by adjusting the arm. Review contact timings in the timeline, then click Apply Correction. Does not reposition the whole body for hanging poses.":
        "通过调整手臂减少手部在地面或桌面支撑时的滑动。先在时间轴中检查接触时间，然后点击“应用校正”。不会为悬挂姿势重新定位整个身体。",
    "Lock Preset": "锁定预设",
    "Weak": "弱",
    "Normal": "标准",
    "Strong": "强",
    "Choose contact strength. Normal is the starting point. Apply Correction to update; manually edited timings stay unchanged.":
        "选择接触强度。“标准”是起点。点击“应用校正”更新；手动编辑的时间保持不变。",
    "Ground Contact / Correction Floor": "地面接触 / 校正地面",
    "Auto Floor Height": "自动地面高度",
    "Estimate floor height from the motion. Turn off to enter the height yourself.":
        "根据动作估计地面高度。关闭后可手动输入高度。",
    "Floor Height (World Y)": "地面高度（世界 Y）",
    "Floor height in meters along the vertical Y axis. Turn off Auto Floor Height to edit. The gray reference grid stays at zero.":
        "沿垂直 Y 轴的地面高度（米）。关闭“自动地面高度”后可编辑。灰色参考网格始终保持在零。",
    "Higher values raise the correction floor. Use the Correction Floor checkbox to preview it; Apply Correction updates the motion.":
        "数值越大，校正地面越高。可勾选“校正地面”预览；点击“应用校正”更新动作。",
    "Pelvis Height Offset (from Auto)": "骨盆高度偏移（相对自动值）",
    "0 keeps automatic hip height. Positive values undo some automatic lowering; negative values lower the hips further during contact. Raising can weaken foot locks. Apply Correction to update.":
        "0 表示保持自动髋部高度。正值会抵消部分自动降低；负值会在接触期间进一步降低髋部。提高数值可能削弱脚部锁定。请点击“应用校正”更新。",
    "Automatic lowering varies by frame.": "自动降低值会随帧变化。",
    "Apply Correction": "应用校正",
    "Update contact correction using these settings and timeline timings. Rebuilds the preview and export without running the AI model again.":
        "使用这些设置和时间轴时间更新接触校正。无需重新运行 AI 模型即可重建预览和导出。",
    "Track Face": "追踪面部",
    "Track each checked person’s face with MediaPipe on CPU. First use downloads the optional runtime and model. Holds the last tracked expression through gaps.":
        "在 CPU 上使用 MediaPipe 追踪每个勾选人物的面部。首次使用会下载可选运行时和模型。追踪中断期间保持最后的表达式。",
    # Resources / actions
    "Processing Resources": "处理资源",
    "Resource Mode": "资源模式",
    "Automatic": "自动",
    "Low Memory": "低内存",
    "Automatic uses the fast path when memory is available and switches supported stages to Low Memory when needed. Low Memory uses CPU loading and offloading; it can be slower and use more RAM. Model precision and video frames are unchanged.":
        "“自动”在有内存时使用快速路径，并在需要时将支持的阶段切换到低内存。“低内存”使用 CPU 加载和卸载，可能更慢且占用更多内存。模型精度和视频帧不变。",
    "Resource Safety": "资源安全",
    "GVHMR Models": "GVHMR 模型",
    "Model Manager": "模型管理器",
    "Download or import the files needed by the selected AI model.": "下载或导入所选 AI 模型所需的文件。",
    "Analyze 2D": "分析 2D",
    "Find body points in the video for GVHMR refinement. Reconstruct 3D normally includes this step when needed.":
        "在视频中查找身体关键点，用于 GVHMR 细化。“重建 3D”在需要时通常包含此步骤。",
    "Reconstruct 3D": "重建 3D",
    "Create 3D motion for checked people in the trimmed video range using the selected model and settings. Reuses valid completed steps.":
        "使用所选模型和设置，为裁剪范围内的勾选人物创建 3D 动作。会复用有效的已完成步骤。",
    "Prepare Preview": "准备预览",
    "Prepare the 3D mesh and skeleton from the selected motion result. Available after reconstruction; does not run AI inference again.":
        "根据所选动作结果准备 3D 网格和骨架。重建后可用；不会再次运行 AI 推理。",
    "Cancel Job": "取消任务",
    "Stop the current processing queue. Completed results are kept.": "停止当前处理队列，已完成的结果会保留。",
    "Step left estimates time for the current step; Total left estimates the remaining queue. Estimates appear once enough timing data is available and may change.":
        "“本步剩余”估计当前步骤所需时间；“总剩余”估计剩余队列。有足够时间数据后才会显示，且可能变化。",
    # Menus
    "File": "文件",
    "&File": "文件(&F)",
    "Help": "帮助",
    "&Help": "帮助(&H)",
    "Open Video...": "打开视频...",
    "Choose a video to create motion from.": "选择用于生成动作的视频。",
    "Open Project...": "打开项目...",
    "Open saved motion and settings without reconstructing the video.": "打开已保存的动作和设置，无需重新重建视频。",
    "Import Character...": "导入角色...",
    "Import a Mixamo FBX, VRM or PMX humanoid. Right-click its People row to retarget a source person.":
        "导入 Mixamo FBX、VRM 或 PMX 人形角色。右键点击其人物行可重定向到源人物。",
    "Save Project As...": "项目另存为...",
    "Save a separate project folder with a new name and location, including its video, motion and settings. Continue working in the saved copy.":
        "以新名称和位置保存独立的项目文件夹，包括视频、动作和设置。保存后在副本中继续工作。",
    "Export...": "导出...",
    "Export the displayed motion as FBX, BVH or a portable Blender project. Choose the current take or all takes of checked people when available. MAMMA also offers a whole-scene Blender bundle.":
        "将显示的动作导出为 FBX、BVH 或可移植的 Blender 工程。可用时可选择当前 take 或勾选人物的全部 take。MAMMA 还提供整场景 Blender 打包。",
    "Export Preview...": "导出预览...",
    "Save the selected input video beside the current 3D viewport as MP4 over the timeline trim. Keeps the current view, visible people/characters and viewport overlays. Includes source audio when available. Not available in PEAR live mode.":
        "将所选输入视频按时间轴裁剪范围保存为当前 3D 视口旁的 MP4。保留当前视图、可见人物/角色和视口叠加。有源音频时会包含。PEAR 实时模式不可用。",
    "Open Project Folder": "打开项目文件夹",
    "Open the current project folder in File Explorer.": "在文件资源管理器中打开当前项目文件夹。",
    "Exit": "退出",
    "Close RGB MoCap.": "关闭 RGB MoCap。",
    "Check System": "检查系统",
    "Check hardware and required software. Results appear in the Console.": "检查硬件和所需软件。结果显示在控制台中。",
    "Controls": "操作说明",
    "Show keyboard shortcuts and workspace controls.": "显示键盘快捷键和工作区操作。",
    "Workspace Controls": "工作区操作",
    #Camera panel
    "Motion x ": "位移 x ",
    "Rotation only": "仅旋转",
    "Refine saved camera rotation using background features. Only validated corrections up to 2 degrees are applied. Unreliable samples retain the original camera. CPU processing; no motion re-inference or camera-position correction. Off keeps the original tracking.":
        "使用背景特征细化已保存的相机旋转。仅应用验证通过且不超过 2 度的修正。不可靠的样本保留原始相机。CPU 处理；不会重新推断动作或校正相机位置。关闭时保留原始追踪。",
    "Estimated camera movement: 1 uses the stored estimate, 0 fixes the camera center. Adjust the approximate distance scale. Camera gizmos only; video overlays and motion are unchanged.":
        "估计的相机移动：1 使用已保存的估计值，0 固定相机中心。调整近似距离比例。仅影响相机辅助显示；视频叠加和动作不变。",
    "Refining camera background rotation...": "正在细化相机背景旋转…",
    "Camera data is paused during processing.": "处理期间相机数据已暂停。",
    "Loading saved cameras...": "正在加载已保存的相机…",
    "Open a reconstructed project to show saved cameras.": "打开已重建的项目以显示已保存的相机。",
    "; original camera retained": "；保留原始相机",
    "Outside saved camera timing.": "超出已保存相机的时序范围。",
    "cached; no new processing": "已缓存；无新处理",
    " | no source bones at this time": " | 此刻无源骨骼",
    "Saved camera changed during background refinement. Reload the camera preview.":
        "背景细化期间已保存的相机发生变化。请重新加载相机预览。",
    "Saved camera data is incomplete. Prepare the motion preview before displaying cameras.":
        "已保存的相机数据不完整。请先准备动作预览再显示相机。",
    " Last result: ": " 最近结果：",
    " | saved camera / displayed source frame": " | 已保存相机 / 显示源帧",
    " | about ": " | 约 ",
    "s remaining": " 秒剩余",
    "Camera background refinement (": "相机背景细化（",
    "Refining camera background rotation": "正在细化相机背景旋转",
    ". Original camera retained.": "。保留原始相机。",
    " Background camera refinement failed: ": " 背景相机细化失败：",
    # Painted overlays
    "User Perspective": "用户视角",
    "Front Perspective": "前视视角",
    "Back Perspective": "后视视角",
    "Right Perspective": "右视视角",
    "Left Perspective": "左视视角",
    "Top Perspective": "顶视视角",
    "Bottom Perspective": "底视视角",
    "Open a video to begin": "打开视频开始",
    "No motion loaded": "未加载动作",
    "Reconstruct a motion or open a project": "重建动作或打开项目",
    "to compare the initial and refined animation.": "以对比初始与细化后的动画。",
    "LMB: Orbit  |  MMB / RMB: Pan  |  Wheel: Zoom  |  Double-click: Frame":
        "左键：旋转  |  中键 / 右键：平移  |  滚轮：缩放  |  双击：适配",
    "Frame": "帧",
    "Video": "视频",
    "Motion": "动作",
    "Source clip": "源片段",
    "Body animation": "身体动画",
    "No motion data": "无动作数据",
    "PEAR live preview — no recording": "PEAR 实时预览 — 未录制",
    "L foot": "左脚",
    "R foot": "右脚",
    "L hand": "左手",
    "R hand": "右手",
    "Disabled": "已禁用",
    "Apply Correction to generate locks": "应用校正以生成锁定",
    "Reset All Locks to Automatic": "将所有锁定重置为自动",
    "Reset This Track to Automatic": "将此轨道重置为自动",
    "Add Foot Lock Here": "在此添加脚部锁定",
    "Delete Selected Lock": "删除所选锁定",
    "Undo": "撤销",
    "Redo": "重做",
    "Processing stopped. See the console for details.": "处理已停止。详情请查看控制台。",
    # Floor overlay
    "Correction floor": "校正地面",
    "at grid": "位于网格",
    "above grid": "高于网格",
    "below grid": "低于网格",
    "Auto": "自动",
    "Manual": "手动",
    "Apply Correction to update motion": "应用校正以更新动作",
    "Applied correction floor": "已应用校正地面",
    "Correction off | Reference plane only": "校正已关闭 | 仅参考平面",
    # Stream
    "Waiting for Blender": "等待 Blender 连接",
    "Connected. Check people to stream.": "已连接。请勾选要串流的人物。",
    # Correction settings descriptions
    "Flat Ground uses one correction floor. Multi Level keeps source elevation and locks each stance at its own 3D position. Use for stairs, slopes and climbing. It preserves inferred distal rotations and does not reconstruct terrain. Overhead hand contacts require manual timing.":
        "“平地”使用单一校正地面。“多层”保留源高度，并将每个站姿锁定在其自身的 3D 位置，适用于楼梯、斜坡和攀爬。它保留推断的末端旋转，不重建地形。头顶手部接触需要手动设置时间。",
    "Balanced foot locking. Full position holds in stable contacts, with adaptive transitions and smooth automatic travel handoffs. Inferred foot rotation is retained.":
        "均衡的脚部锁定。稳定接触时保持完整位置，并具有自适应过渡和平滑的自动移动交接。保留推断的脚部旋转。",
    "Firmer holds: keeps lower-confidence contacts and bridges brief grounded dropouts. Stable contacts use full position holds; automatic travel handoffs remain smooth. Avoid deliberate foot slides; inferred foot rotation is retained.":
        "更牢固的锁定：保留置信度较低的接触，并桥接短暂的地面中断。稳定接触使用完整位置保持；自动移动交接仍然平滑。避免刻意的脚部滑动；保留推断的脚部旋转。",
    "Flat Ground": "平地",
    "Multi Level": "多层",
    # Common dialog controls
    "Close": "关闭",
    "Cancel": "取消",
    "Reset": "重置",
    "None": "无",
    "Done": "完成",
    "Failed": "失败",
    "Stopped": "已停止",
    "Processing": "处理中",
    "Continue...": "继续...",
    "Continue": "继续",
    "Format": "格式",
    "Export": "导出",
    "Track": "追踪",
    "Auto Download": "自动下载",
    "Download All": "全部下载",
    "Import...": "导入...",
    "Manual Download...": "手动下载...",
    "Open Download Page": "打开下载页面",
    "Video Error": "视频错误",
    "Motion Model Guide": "动作模型指南",
    "Motion model descriptions and short-clip benchmarks": "动作模型说明与短视频基准",
    "Close the model guide.": "关闭模型指南。",
    "Close Model Manager. Any running download or import continues in the main workspace.":
        "关闭模型管理器。正在进行的下载或导入会继续在主工作区运行。",
    "Close these download instructions.": "关闭这些下载说明。",
    "Stop the current download or import queue. Completed files are kept.":
        "停止当前的下载或导入队列，已完成的文件会保留。",
    "Download missing public model files. Files requiring registration must be downloaded manually and imported. Completed downloads are kept if you cancel or retry.":
        "下载缺失的公开模型文件。需要注册的文件必须手动下载后导入。取消或重试时已完成的下载会保留。",
    "Download this file automatically. If it fails, use Manual Download or Import an existing copy.":
        "自动下载此文件。若失败，请使用“手动下载”或“导入”已有副本。",
    "Downloads complete. Check Model Manager for any required imports.":
        "下载完成。请在模型管理器中检查需要导入的文件。",
    "Show download links and instructions. Download in your browser, then use Import in the instructions or this row.":
        "显示下载链接和说明。在浏览器中下载后，使用说明中的“导入”或此行的“导入”。",
    "Choose a model file you already downloaded. The app checks it before replacing any existing file.":
        "选择已下载的模型文件。应用会在替换现有文件前先检查。",
    "Select the downloaded model file to check and import it. These instructions stay open.":
        "选择已下载的模型文件进行检查和导入。此说明会保持打开。",
    "Open the model provider website in your browser.": "在浏览器中打开模型提供方网站。",
    "Model setup complete.": "模型设置完成。",
    "Missing models:": "缺少模型：",
    "Missing required models:": "缺少必需模型：",
    "Prepare these models first: ": "请先准备这些模型： ",
    "Downloading ": "正在下载 ",
    "Importing ": "正在导入 ",
    "Stopping...": "正在停止...",
    "Stopping…": "正在停止…",
    " · Project loaded  · ": " · 项目已加载  · ",
    " (Space)": "（空格）",
    " · Elapsed ": " · 已用 ",
    "Motion export complete.": "动作导出完成。",
    "Motion loaded. Play the animation or adjust the video clip range.":
        "动作已加载。可播放动画或调整视频片段范围。",
    "Selected motion unavailable. Use Apply Correction to update the preview.":
        "所选动作不可用。请使用“应用校正”更新预览。",
    "Selected motion is unavailable or has pending correction edits. Apply Correction / Prepare Preview before exporting.":
        "所选动作不可用或仍有未应用的校正修改。导出前请先“应用校正 / 准备预览”。",
    "Selected motion unavailable or has pending correction edits. Apply Correction / Prepare Preview before exporting.":
        "所选动作不可用或仍有未应用的校正修改。导出前请先“应用校正 / 准备预览”。",
    "The last applied correction is outdated or unavailable. Apply Correction before export.":
        "上次应用的校正已过期或不可用。导出前请先应用校正。",
    "Correction settings changed. Preview shows the last applied motion.\nApply Correction to update the pelvis, contacts and FBX.":
        "校正设置已更改。预览显示上次应用的动作。\n请应用校正以更新骨盆、接触和 FBX。",
    "Correction settings changed or result unavailable.\nUse Apply Correction to update the preview.":
        "校正设置已更改或结果不可用。\n请使用“应用校正”更新预览。",
    # People panel
    "Reason: This person has no saved takes.": "原因：此人物没有已保存的 take。",
    "What to do: Run Reconstruct 3D.": "处理方法：运行“重建 3D”。",
    "observed frames": "观测帧",
    "Check to extract and show; select to edit. Right-click to rename.":
        "勾选以提取并显示；选中可编辑。右键可重命名。",
    "Check to extract and show; select to edit. Use Find person for identity-aware selection.":
        "勾选以提取并显示；选中可编辑。使用“查找人物”可按身份选择。",
    "This tracker may switch people when they cross or overlap.":
        "当人物交叉或重叠时，此追踪器可能切换目标。",
    "Check to reconstruct and show; select to edit. Right-click to rename.":
        "勾选以重建并显示；选中可编辑。右键可重命名。",
    " | Automatic single-person target | ": " | 自动单人目标 | ",
    " | GEM-X primary person": " | GEM-X 主要人物",
    "Check to show in the viewport.": "勾选以在视口中显示。",
    "Auto Scene Floor": "自动场景地面",
    "Floor Height (Shared World Y)": "地面高度（共享世界 Y）",
    "Correction Floor below the viewport shows the shared plane for all people.":
        "视口下方的“校正地面”显示所有人共享的平面。",
    "Higher values raise the correction floor.": "数值越大，校正地面越高。",
    "Apply Correction updates available actors.": "“应用校正”会更新可用的人物。",
    "Enable Correction Floor below the viewport to preview this height.":
        "请勾选视口下方的“校正地面”来预览此高度。",
    "Apply Correction updates the motion.": "“应用校正”会更新动作。",
    "Visible motion interval": "可见动作区间",
    "Choose a visible section of this person's motion. Separate takes avoid filling gaps while the person is out of view.":
        "选择此人物动作中可见的区间。分段 take 可避免在人物离开画面时填补空缺。",
    "People Help": "人物帮助",
    "Show how to choose, rename and display people.": "说明如何选择、重命名和显示人物。",
    "People: check to extract and show, select to edit": "人物：勾选以提取并显示，选中可编辑",
    "Check to reconstruct and show; select to edit. Use ? for help.":
        "勾选以重建并显示；选中可编辑。点击 ? 查看帮助。",
    "Person tracking model": "人物追踪模型",
    "Find people in the video so you can choose who to reconstruct. Useful for multiple people or a specific person.":
        "在视频中查找人物，以便选择要重建的对象。适用于多人物或特定人物。",
    "SAM 3.1 Runtime": "SAM 3.1 运行时",
    "Prepare SAM 3.1 in Model Manager.": "请在模型管理器中准备 SAM 3.1。",
    "Prepare person detection models: ": "请准备人物检测模型： ",
    "Prepare the required motion models first.": "请先准备所需的动作模型。",
    "Check at least one person in the People list to extract motion.":
        "请在人物列表中至少勾选一个人物来提取动作。",
    "Seek to a frame inside the trim before marking people.":
        "请先定位到裁剪范围内的帧，再标记人物。",
    "Reconstruct a person before applying the shared scene floor.":
        "请先重建人物，再应用共享场景地面。",
    "Rename Person": "重命名人物",
    "Rename...": "重命名...",
    "Shared scene unavailable: ": "共享场景不可用： ",
    "Reconstruct 3D automatically tracks one person. For several people or a specific person, use Find person first.":
        "“重建 3D”会自动追踪一个人物。若有多人或需要特定人物，请先使用“查找人物”。",
    "Check a person to reconstruct and show them. Select a row to preview their motion and edit their contact timings. Selecting a row does not change its checkbox.":
        "勾选人物即可重建并显示。选中某行可预览其动作并编辑接触时间。选中行不会改变其勾选状态。",
    "Right-click a row to rename it. Click its color square to change the display color. Names are used for FBX files and rigs; colors affect the preview only.":
        "右键点击行可重命名。点击颜色方块可更改显示颜色。名称用于 FBX 文件和骨架；颜色仅影响预览。",
    "Use the take list to switch between saved frame ranges and see which results are ready.":
        "使用 take 列表可切换已保存的帧区间，并查看哪些结果已就绪。",
    "Automatic single-person tracking may switch people when they cross or overlap. Use Find person when keeping a specific identity matters.":
        "自动单人追踪在人物交叉或重叠时可能切换目标。若需要保持特定身份，请使用“查找人物”。",
    # Workspace help
    "Motion Workspace": "运动工作区",
    "Click or drag the frame ruler, or drag the blue frame-number box to seek.":
        "点击或拖动帧标尺，或拖动蓝色帧号框来定位。",
    "The thin playhead line does not capture clicks.": "细播放头线不会响应点击。",
    "Wheel: zoom | Shift + wheel or MMB: pan": "滚轮：缩放 | Shift + 滚轮或中键：平移",
    "Video clip edges: trim the playback and reconstruction range.":
        "视频片段边缘：裁剪播放和重建范围。",
    "Frame All: fit the full timeline | Reset Trim: restore the full clip.":
        "全部适配：显示完整时间轴 | 重置裁剪：恢复完整片段。",
    "L/R foot and L/R hand: drag empty space to add a lock.":
        "左/右脚和左/右手：在空白处拖动可添加锁定。",
    "Drag a lock to move it; drag its edges to resize it.":
        "拖动锁定可移动；拖动其边缘可调整大小。",
    "Double-click empty space to add a short lock.": "双击空白处可添加短锁定。",
    "Delete: remove selected lock | Ctrl+Z / Ctrl+Y: undo / redo":
        "Delete：删除所选锁定 | Ctrl+Z / Ctrl+Y：撤销 / 重做",
    "Right-click: editing and reset-to-automatic commands.":
        "右键：编辑和重置为自动的命令。",
    "Apply Correction updates the preview motion and FBX after timing edits.":
        "编辑时间后，应用校正会更新预览动作和 FBX。",
    "Space: Play / Pause": "空格：播放 / 暂停",
    "Left / Right: Step one frame": "左 / 右：步进一帧",
    "Shift + Left / Right: Step one second": "Shift + 左 / 右：步进一秒",
    "Home / End: First / last frame": "Home / End：第一帧 / 最后一帧",
    "Viewport: LMB orbit, MMB / RMB pan, wheel zoom":
        "视口：左键旋转，中键 / 右键平移，滚轮缩放",
    "Gizmo: click an axis to align the view": "坐标轴：点击某轴可对齐视图",
    "Timeline: drag video clip edges to trim": "时间轴：拖动视频片段边缘进行裁剪",
    "Click the frame ruler or drag the blue frame box to seek":
        "点击帧标尺或拖动蓝色帧框来定位",
    "Wheel to zoom; MMB to pan; Reset Trim restores the full clip":
        "滚轮缩放；中键平移；重置裁剪恢复完整片段",
    "Click ? in the timeline header for editing help.":
        "点击时间轴标题栏中的 ? 查看编辑帮助。",
    "Playback and reconstruction use the selected video clip range.":
        "播放和重建使用所选的视频片段范围。",
    "The mesh shows the selected motion result.": "网格显示所选的动作结果。",
    "FlowHMR and ExMR track fingers directly. GVHMR uses optional HandFlow for finger tracking.":
        "FlowHMR 和 ExMR 直接追踪手指。GVHMR 使用可选的 HandFlow 进行手指追踪。",
    "Use File > Export to choose FBX, BVH or a portable Blender project and save the displayed animation.":
        "使用“文件 > 导出”选择 FBX、BVH 或可移植 Blender 工程，保存当前显示的动作。",
    "Automatic selects 1-16 frames from available VRAM/RAM and image size. Tests of 4 to 16 frames reduced warm SAM feature time by 16-23%, with allocated VRAM about 3.84 to 5.43 GiB. Low Memory and this option off use one frame. Small numerical motion differences are possible. Applies on Reconstruct 3D; whole-job gains vary.":
        "“自动”会根据可用显存/内存和图像尺寸选择 1–16 帧。4 至 16 帧的测试将 SAM 热特征时间缩短了 16–23%，分配显存约 3.84 至 5.43 GiB。“低内存”或关闭此选项时使用一帧。动作可能出现细微数值差异。下次运行“重建 3D”时生效；整体任务收益因情况而异。",
    "Infer hands every 4 frames and interpolate the hand features between them. Faster and uses less VRAM, but finger accuracy may decrease. Body/wrist motion and automatic contact timing can also change. Tests: 41-49% less SAM feature time and allocated VRAM 5.43 to 4.21 GiB at batch 16. Off infers hands every frame. Applies on Reconstruct 3D.":
        "每 4 帧推断一次手部，并在其间插值手部特征。速度更快、显存占用更少，但手指精度可能下降。身体/手腕动作和自动接触时间也可能改变。测试：批量 16 时 SAM 特征时间减少 41–49%，分配显存从 5.43 降至 4.21 GiB。关闭时每帧推断手部。在“重建 3D”时生效。",
    "Prepare hand crops on the GPU. Short tests: about 10-15% faster SAM features, with little extra VRAM beyond the selected batch size. Different image interpolation can change motion (about 1 mm at the 95th percentile; up to 5 mm in these tests). Model precision stays unchanged. Applies on Reconstruct 3D; results vary.":
        "在 GPU 上准备手部裁剪。短测结果：SAM 特征约快 10–15%，除所选批量外显存增加很少。不同的图像插值可能改变动作（95 百分位约 1 mm；这些测试中最高 5 mm）。模型精度不变。在“重建 3D”时生效；结果因情况而异。",
    # Project / model workspace
    " has no saved motion in this project. Use Reconstruct 3D.":
        " 在此项目中没有已保存的动作。请运行“重建 3D”。",
    " · No saved motion for the selected model": " · 所选模型没有已保存的动作",
    "Cannot open project: ": "无法打开项目： ",
    "Cannot switch model: ": "无法切换模型： ",
    "MAMMA inputs loaded. Prepare its runtime and models in Model Manager, then Reconstruct 3D.":
        "MAMMA 输入已加载。请在模型管理器中准备其运行时和模型，然后运行“重建 3D”。",
    "Source ": "源 ",
    # Stream panel
    "Blender stream could not open port ": "Blender 串流无法打开端口 ",
    "Blender stream could not read motion: ": "Blender 串流无法读取动作： ",
    "Blender stream port": "Blender 串流端口",
    "Blender stream: ": "Blender 串流： ",
    "Match this port in Blender. Press Enter or leave the field to apply.":
        "请在 Blender 中匹配此端口。按 Enter 或离开输入框即可应用。",
    "People to stream": "要串流的人物",
    "Port": "端口",
    "Reset Blender stream port": "重置 Blender 串流端口",
    "Restore the default Blender stream port (": "恢复默认 Blender 串流端口（",
    "Stream target": "串流目标",
    "Target": "目标",
    # Camera / face overlay
    "Show saved cameras. Display only. ": "显示已保存的相机。仅用于显示。 ",
    "Face overlay unavailable: ": "面部叠加不可用： ",
    "Face tracking unavailable: ": "面部追踪不可用： ",
    "Show the skeleton used for FBX export. Display only.\nIn Blender, use Scale 1 and leave Automatic Bone Orientation off to keep its axes.":
        "显示用于 FBX 导出的骨架。仅用于显示。\n在 Blender 中使用缩放 1，并关闭自动骨骼方向，以保持其坐标轴。",
    "Show the skeleton used for FBX export. Display only.": "显示用于 FBX 导出的骨架。仅用于显示。",
    "In Blender, use Scale 1 and leave Automatic Bone Orientation off to keep its axes.":
        "在 Blender 中使用缩放 1，并关闭自动骨骼方向，以保持其坐标轴。",
    # Character panel
    "Right-click > Retarget to choose a source person. Check to show; uncheck to hide.":
        "右键 > 重定向以选择源人物。勾选显示；取消勾选隐藏。",
    " · Needs retarget": " · 需要重定向",
    "). Apply Correction also updates linked characters. Retarget again after replacing source motion.":
        "）。“应用校正”也会更新关联角色。替换源动作后请重新重定向。",
    "Apply contact changes before retargeting.": "请在重定向前应用接触修改。",
    "Baked from ": "烘焙自 ",
    "Cannot load characters: ": "无法加载角色： ",
    "Character job cancelled.": "角色任务已取消。",
    "Character motion is out of date. Apply Correction or retarget it again.":
        "角色动作已过期。请应用校正或重新重定向。",
    "Character preview ready.": "角色预览已就绪。",
    "Character preview: ": "角色预览： ",
    "Character processing failed. See Console.": "角色处理失败。请查看控制台。",
    "Character ready · ": "角色已就绪 · ",
    "Character · ": "角色 · ",
    "Export Character": "导出角色",
    "Export Character...": "导出角色...",
    "Import Character": "导入角色",
    "Imported session characters were kept separately: the project would exceed 8 characters.":
        "已单独保留本次会话导入的角色：项目将超过 8 个角色。",
    "Remove Character": "移除角色",
    "Replace existing files with these names?": "要替换这些名称的现有文件吗？",
    "Replace the existing file?": "要替换现有文件吗？",
    "Rest pose. No motion assigned.": "静止姿势。未分配动作。",
    "No prepared source motion": "无已准备的源动作",
    "s elapsed": " 秒已用",
    "Unreadable character index backed up to ": "无法读取的角色索引已备份至 ",
    "Up to 8 characters are supported per project.": "每个项目最多支持 8 个角色。",
    # PEAR
    "PEAR support is included in install.cmd and update.cmd. Uses the existing shared runtime; Camera Align uses a small Flow-runtime support overlay. No CUDA compiler is needed. VGGT and GeoCalib are optional for multiple fixed views; model files are prepared separately below.":
        "PEAR 支持已包含在 install.cmd 和 update.cmd 中。使用现有的共享运行时；相机对齐使用一个小的 Flow 运行时支持叠加层，无需 CUDA 编译器。VGGT 和 GeoCalib 对多固定视角是可选的；模型文件在下方单独准备。",
    "Align one or more fixed views using VGGT and GeoCalib. A single view uses an estimated body-to-depth scale. Show the person and floor; multiple videos must be synchronized. Start Live Tracking aligns automatically.":
        "使用 VGGT 和 GeoCalib 对齐一个或多个固定视角。单一视角使用估计的身体到深度比例。请让人物和地面可见；多个视频必须同步。“开始实时追踪”会自动对齐。",
    "Bone Rotation": "骨骼旋转",
    "Bone scale changed; run Camera Align again.": "骨骼比例已改变；请再次运行相机对齐。",
    "Camera Align": "相机对齐",
    "Click Start Live Tracking to begin.": "点击“开始实时追踪”以开始。",
    "Fixed-length body and finger bones with lightweight live foot locking. No per-frame body mesh, recording, offline correction, retargeting or export. Keep cameras fixed.":
        "固定长度的身体和手指骨骼，带轻量实时脚部锁定。没有逐帧身体网格、录制、离线校正、重定向或导出。请保持相机固定。",
    "Foot Lock": "脚部锁定",
    "Filter Strength": "滤波强度",
    "Higher values reduce jitter but add more delay.": "数值越大，抖动越小，但延迟越高。",
    "Live tracking · ": "实时追踪 · ",
    "Loading PEAR · ": "正在加载 PEAR · ",
    "No person visible.": "未检测到人物。",
    "One Euro Filter": "One Euro 滤波",
    "PEAR experimental preview · Tracking and pose estimates may be unstable.":
        "PEAR 实验性预览 · 追踪和姿态估计可能不稳定。",
    "PEAR live video preview": "PEAR 实时视频预览",
    "Open a video or select a webcam, then click Start Live Tracking. Stop releases the models and webcam.":
        "打开视频或选择摄像头，然后点击“开始实时追踪”。“停止”会释放模型和摄像头。",
    "For video, click or drag the frame ruler to infer the current frame. During playback, the processed video frame and its pose appear together with a small delay. Old requests are skipped. Pause or seek to inspect an exact frame.":
        "对于视频，点击或拖动帧标尺来推断当前帧。播放时，处理后的视频帧及其姿态会略有延迟地同时显示。旧请求会被跳过。暂停或定位可检查确切帧。",
    "Selecting a webcam disables video timeline controls. No motion is recorded or exported in this mode.":
        "选择摄像头会禁用视频时间轴控件。此模式下不会录制或导出动作。",
    "PEAR Models": "PEAR 模型",
    "PEAR Settings": "PEAR 设置",
    "PEAR: ": "PEAR： ",
    "Prepare missing PEAR models in Model Manager.": "请在模型管理器中准备缺失的 PEAR 模型。",
    "Preview ": "预览 ",
    "Recalculate bones from the displayed pose, then align cameras again. Video playback pauses.":
        "根据显示的姿势重新计算骨骼，然后再次对齐相机。视频播放会暂停。",
    "Reduce motion jitter in video and webcam input.": "减少视频和摄像头输入中的动作抖动。",
    "Requested webcam capture size. Actual size depends on the driver. Lower resolution may reduce camera and detector cost.":
        "请求的摄像头采集尺寸。实际尺寸取决于驱动。较低分辨率可降低相机和检测器开销。",
    "Reset Bones": "重置骨骼",
    "Resetting bones from the displayed pose…": "正在根据显示姿势重置骨骼…",
    "Smooth body and finger rotations.": "平滑身体和手指旋转。",
    "Smooth estimated world position.": "平滑估计的世界位置。",
    "Stabilize planted feet with small, smooth leg corrections. Camera alignment is required.":
        "通过小幅平滑的腿部修正稳定着地的脚。需要相机对齐。",
    "Start Live Tracking": "开始实时追踪",
    "Stop": "停止",
    "Stopping previous PEAR session…": "正在停止之前的 PEAR 会话…",
    "Tracking stopped.": "追踪已停止。",
    "Try camera alignment, then start tracking. If alignment fails, track the selected camera without fusion. Stop releases the models and webcam.":
        "请先尝试相机对齐，再开始追踪。若对齐失败，可在不融合的情况下追踪所选相机。“停止”会释放模型和摄像头。",
    "Updating current video frame…": "正在更新当前视频帧…",
    "Webcam 1280 × 720": "摄像头 1280 × 720",
    "Webcam 640 × 480": "摄像头 640 × 480",
    "World Position": "世界位置",
    "Move the pelvis using estimated position. Off fixes its current position, including height; rotation is unchanged.":
        "使用估计位置移动骨盆。关闭时固定其当前位置（包括高度）；旋转不变。",
    "Show fixed-length PEAR body and finger bones. Use Reset Bones to recalibrate their lengths from the displayed pose. Display only; no animation export in this mode.":
        "显示固定长度的 PEAR 身体和手指骨骼。使用“重置骨骼”可根据显示姿势重新校准其长度。仅用于显示；此模式不导出动画。",
    "Choose 1–32 PEAR camera videos.": "请选择 1–32 个 PEAR 相机视频。",
    "Choose an assigned webcam thumbnail to preview it.": "选择已分配的摄像头缩略图进行预览。",
    "Click Start Live Tracking for pose tracking.": "点击“开始实时追踪”进行姿态追踪。",
    "Number of webcam slots. Assign a different device to every slot. Video files determine their own camera count.":
        "摄像头槽位数量。请为每个槽位分配不同的设备。视频文件决定其自身的相机数量。",
    "Opening PEAR camera videos…": "正在打开 PEAR 相机视频…",
    "Opening webcam preview…": "正在打开摄像头预览…",
    "PEAR Camera Align: ": "PEAR 相机对齐： ",
    "PEAR camera thumbnails": "PEAR 相机缩略图",
    "Refresh connected webcams.": "刷新已连接的摄像头。",
    "Rotate this input clockwise before display and tracking. 90 turns right; −90 turns left.":
        "在显示和追踪前将此输入顺时针旋转。90 为向右；−90 为向左。",
    "Selected video rotation": "所选视频旋转",
    "Starting tracking without camera alignment…": "未进行相机对齐，直接开始追踪…",
    "Waiting for webcam frames…": "正在等待摄像头帧…",
    "Webcam ": "摄像头 ",
    "Webcam preview": "摄像头预览",
    "Webcam preview · ": "摄像头预览 · ",
    "Webcam slot ": "摄像头槽位 ",
    "Webcams": "摄像头",
    "Aligning fixed cameras · ": "正在对齐固定相机 · ",
    "Assign every slot before starting tracking.": "开始追踪前请分配每个槽位。",
    "Camera Align · Preparing background and body-scale samples…":
        "相机对齐 · 正在准备背景和身体比例样本…",
    "Cancel Camera Align": "取消相机对齐",
    "Camera ": "相机 ",
    " camera videos · ": " 个相机视频 · ",
    " · common range ": " · 公共范围 ",
    " · Source ": " · 源 ",
    " · Timeline ": " · 时间轴 ",
    "Count": "数量",
    " s elapsed. Click to cancel.": " 秒已用。点击取消。",
    " PEAR camera videos · synchronized starts required · common range ":
        " 个 PEAR 相机视频 · 需要同步开始 · 公共范围 ",
    " inference fps": " 推理 fps",
    " models ready": " 个模型就绪",
    " ms delay": " 毫秒延迟",
    " ms/frame · ": " 毫秒/帧 · ",
    # MAMMA
    " camera videos loaded. Common trim applies to every camera; video starts must already be synchronized. Use synchronized views of the same performance, then Reconstruct 3D.":
        " 个相机视频已加载。公共裁剪应用于每个相机；视频起始必须已同步。请使用同一表演的同步视角，然后运行“重建 3D”。",
    " camera videos · ": " 个相机视频 · ",
    "Camera Calibration": "相机标定",
    "Camera calibration loaded: ": "相机标定已加载： ",
    "Cannot import camera calibration: ": "无法导入相机标定： ",
    "Cannot open camera videos: ": "无法打开相机视频： ",
    "Cannot start MAMMA: ": "无法启动 MAMMA： ",
    "Checking camera calibration...": "正在检查相机标定...",
    "Checking camera videos and preparing thumbnails...": "正在检查相机视频并生成缩略图...",
    "Create 3D motion for checked people in the trimmed video range using the selected model.":
        "使用所选模型，为裁剪范围内的勾选人物创建 3D 动作。",
    "Import Camera Data...": "导入相机数据...",
    "Load JSON or MAMMA YAML calibration for these videos. Camera names must match filenames without extensions; use original image sizes and metres. See docs/MAMMA.md for the format and docs/samples/mamma-camera-example.json for a synthetic example.":
        "为这些视频加载 JSON 或 MAMMA YAML 标定。相机名称必须与不含扩展名的文件名一致；使用原始图像尺寸和米制单位。格式见 docs/MAMMA.md，合成示例见 docs/samples/mamma-camera-example.json。",
    "MAMMA camera thumbnails": "MAMMA 相机缩略图",
    "MAMMA runtime required. Open Model Manager > Runtime Setup.":
        "需要 MAMMA 运行时。请打开“模型管理器 > 运行时设置”。",
    "Manual Camera Data": "手动相机数据",
    "Number of people": "人物数量",
    "Open synchronized, fixed-camera videos of the same performance. All videos share one trim range, starting at the same time. Select a thumbnail to change the preview camera.":
        "打开同一表演的同步固定相机视频。所有视频共享一个裁剪范围，并从同一时间开始。选择缩略图可切换预览相机。",
    "Prepare the missing MAMMA models first.": "请先准备缺失的 MAMMA 模型。",
    "Preview camera ": "预览相机 ",
    "Reference Height (m)": "参考高度（米）",
    "Reference height in metres": "参考高度（米）",
    "RGB MoCap | MAMMA Multi-View Inputs": "RGB MoCap | MAMMA 多视角输入",
    "VGGT-Omega + GeoCalib (Automatic)": "VGGT-Omega + GeoCalib（自动）",
    "0 = automatically detect the number of people. Set 1-8 to specify how many people to track if someone is missed or a background person is included. Count each person once across all cameras. Find person is not needed.":
        "0 = 自动检测人物数量。若有人被遗漏或背景人物被包含，可设为 1–8 指定追踪人数。每个人在所有相机中只计一次。无需使用“查找人物”。",
    "MAMMA detects and matches people across the camera videos during Reconstruct 3D. Find person is not needed. Set People to 0 for automatic detection, or 1-8 for the expected number of people. The first camera should show the intended people clearly.\n\nAfter reconstruction, check rows to show people and select a row to edit its contact timings. Right-click to rename; click the color square to change its preview color. Source motion is preserved.":
        "MAMMA 在“重建 3D”期间跨相机视频检测并匹配人物。无需使用“查找人物”。将“人物数量”设为 0 可自动检测，或设为 1–8 表示预期人数。第一个相机应清晰显示目标人物。\n\n重建后，勾选行可显示人物，选中行可编辑其接触时间。右键可重命名；点击颜色方块可更改预览颜色。源动作会保留。",
    "Reconstruct the same performance from two or more synchronized fixed-camera videos. No fixed camera-count maximum; available RAM and VRAM determine practical capacity. Uses SAM 2.1 masks, MAMMA FP32 landmarks, VGGT or supplied cameras and the full MAMMA body fit. No automatic video synchronization is performed.":
        "从两个或多个同步的固定相机视频重建同一表演。没有固定的相机数量上限；实际容量取决于可用内存和显存。使用 SAM 2.1 掩码、MAMMA FP32 特征点、VGGT 或提供的相机，以及完整的 MAMMA 身体拟合。不会自动进行视频同步。",
    "VGGT has no absolute metric scale. Approximate standing height sets the scene scale. This estimate assumes visible, initially standing people; it does not force every actor to this height. Supplied metric calibration does not use this value.":
        "VGGT 没有绝对米制比例。近似站立高度用于设定场景比例。此估计假设人物可见且初始为站立；不会强制每个角色都为该高度。提供的米制标定不使用此值。",
    "VGGT-Omega estimates fixed-camera placement. GeoCalib estimates background vertical direction before MAMMA 3D fitting. Manual uses your calibration without automatic gravity changes.":
        "VGGT-Omega 估计固定相机位置。GeoCalib 在 MAMMA 3D 拟合前估计背景垂直方向。“手动”使用你的标定，不自动调整重力方向。",
    # PromptHMR
    "Ask PromptHMR to consider the people together. May improve relative placement during interaction; it does not guarantee hand contact or prevent body intersections. Off follows the official default video path. Applies on Reconstruct 3D.":
        "让 PromptHMR 将人物一起考虑。可能改善交互时的相对位置；但不保证手部接触，也不能防止身体穿插。关闭时遵循官方默认视频路径。在“重建 3D”时生效。",
    "Cannot start PromptHMR: ": "无法启动 PromptHMR： ",
    "Fixed Camera": "固定相机",
    "Fixed Camera preserves the existing workflow. Moving Camera tracks background camera rotation and translation with masked DroidCalib and Metric3D scale. Requires optional camera support and two additional model files. Reconstruct 3D to apply; scale and tracking can drift.":
        "“固定相机”保留现有工作流。“移动相机”使用带掩码的 DroidCalib 和 Metric3D 比例追踪背景相机的旋转和平移。需要可选的相机支持和两个额外模型文件。运行“重建 3D”后生效；比例和追踪可能漂移。",
    "Interaction Prompt": "交互提示",
    "Maximum number of people to track together. 0 detects automatically, up to 8 in this app. Start with 2 for a two-person interaction. The intended people should be visible near the beginning; this is not an identity selector. Applies on Reconstruct 3D.":
        "一起追踪的最大人数。0 为自动检测，本应用最多 8。两人交互建议先设为 2。目标人物应在开头附近可见；这不是身份选择器。在“重建 3D”时生效。",
    "Moving Camera / DroidCalib + Metric3D": "移动相机 / DroidCalib + Metric3D",
    "Prepare the missing PromptHMR files in Model Manager.":
        "请在模型管理器中准备缺失的 PromptHMR 文件。",
    "Prepare the Moving Camera files in Model Manager.":
        "请在模型管理器中准备移动相机所需的文件。",
    "PromptHMR Settings": "PromptHMR 设置",
    "PromptHMR tracks people together during Reconstruct 3D; Find person is not needed. Select Fixed or Moving Camera and set People to 2 for a two-person interaction, or 0 for automatic detection (up to 8). The intended people should be visible near the start.\n\nAfter reconstruction, check rows to show people and select a row to edit contacts. All people keep one inferred world. Interaction Prompt does not guarantee contact or prevent intersections. No animated fingers are generated.":
        "PromptHMR 在“重建 3D”期间一起追踪人物；无需使用“查找人物”。选择“固定相机”或“移动相机”，两人交互时将“人物数量”设为 2，或设为 0 自动检测（最多 8）。目标人物应在开头附近可见。\n\n重建后，勾选行可显示人物，选中行可编辑接触。所有人共享一个推断的世界。交互提示不保证接触，也不能防止穿插。不会生成动画手指。",
    "Single-video fixed or moving camera. SAM2 tracking, PromptHMR image/video inference and native world post-optimization. No animated finger inference. Low Memory retains bounded image/depth batches; additional offloading is not implemented.":
        "单视频固定或移动相机。SAM2 追踪、PromptHMR 图像/视频推理和原生世界后优化。不推断动画手指。“低内存”会保留有界的图像/深度批次；未实现额外卸载。",
    "Track and reconstruct people together from one video using the selected camera mode. Preserves the shared inferred scene, then optionally applies Motion Correction. No finger tracking.":
        "使用所选相机模式从一个视频中一起追踪并重建人物。保留共享的推断场景，然后可选地应用动作校正。不进行手指追踪。",
    # GEM-X
    "Export native SOMA as FBX, BVH or a portable Blender bundle. Select a retargeted character to export its motion.":
        "将原生 SOMA 导出为 FBX、BVH 或可移植 Blender 打包。选择已重定向的角色可导出其动作。",
    "GEM-X automatically chooses the primary person from one fixed-camera video. Use a clip where the intended person is clearly visible. Check the row to show the reconstructed person.":
        "GEM-X 会从一个固定相机视频中自动选择主要人物。请使用目标人物清晰可见的片段。勾选行可显示重建的人物。",
    "Prepare the missing GEM-X files in Model Manager.":
        "请在模型管理器中准备缺失的 GEM-X 文件。",
    "Reconstruct one fixed-camera clip as a native SOMA surface and skeleton.":
        "将一个固定相机片段重建为原生 SOMA 表面和骨架。",
    # SAM 3.1 prompt
    "Clear Markers": "清除标记",
    "Enter a text prompt. To keep only specific people, click once on each person in this frame. With no markers, all matches are tracked. Right-click to undo the last marker.":
        "输入文本提示。若要只保留特定人物，请在此帧中逐一点击每个人。没有标记时，所有匹配项都会被追踪。右键可撤销上一个标记。",
    "Find person with SAM 3.1": "使用 SAM 3.1 查找人物",
    "Frame for marking people": "用于标记人物的帧",
    "Tracking text prompt": "追踪文本提示",
    # Face export
    "Export Face": "导出面部",
    "Face export format": "面部导出格式",
    "Save ARKit-style expressions from the source person beside the motion file.":
        "将源人物的 ARKit 风格表情保存在动作文件旁边。",
    "TXT includes tracking status and source timing. Unreal CSV is imported as a Level Sequence.":
        "TXT 包含追踪状态和源时间。Unreal CSV 将作为 Level Sequence 导入。",
    # Preview export
    "Cancelling preview export...": "正在取消预览导出...",
    "Cannot export preview: ": "无法导出预览： ",
    "Export Preview": "导出预览",
    "Export Preview: ": "导出预览： ",
    " fps → ": " fps → ",
    " frames at ": " 帧，位于 ",
    "Preparing preview export...": "正在准备导出预览...",
    # Project saving
    "Cannot save project: ": "无法保存项目： ",
    "Project save cancelled. The current project was kept.": "项目保存已取消。当前项目已保留。",
    "Project saved: ": "项目已保存： ",
    "Save the contact timing successfully before saving a project copy.":
        "保存项目副本前，请先成功保存接触时间。",
    "MAMMA scene export unavailable: ": "MAMMA 场景导出不可用： ",
    # Character export dialog
    "Checked: save the character mesh and skeleton animation. Unchecked: save only the skeleton and animation.":
        "勾选：保存角色网格和骨架动画。取消勾选：仅保存骨架和动画。",
    "FBX (.fbx)": "FBX (.fbx)",
    "VMD (.vmd)": "VMD (.vmd)",
    "Include character mesh": "包含角色网格",
    "Motion only, sampled at 30 fps for the same PMX model. Body and finger animation is saved; facial animation and physics are not generated.":
        "仅动作，按 30 fps 为同一 PMX 模型采样。保存身体和手指动画；不生成面部动画和物理。",
    "Save the retargeted motion. Each take is saved as a separate file.":
        "保存重定向后的动作。每个 take 保存为单独文件。",
    # Source export dialog
    "Choose takes": "选择 take",
    "Choose takes…": "选择 take…",
    "Selected take details": "所选 take 详情",
    "Export scope": "导出范围",
    "Current take": "当前 take",
    "All takes for checked people": "勾选人物的所有 take",
    "Selected takes": "所选 take",
    "Separate Blender files": "单独的 Blender 文件",
    "One Blender file": "单个 Blender 文件",
    "Combine the selected people and takes on one Blender timeline, or export one bundle per take.":
        "将所选人物和 take 合并到一个 Blender 时间轴，或为每个 take 导出单独的打包。",
    "Generic / Blender": "通用 / Blender",
    "3ds Max Biped": "3ds Max Biped",
    "Generic / Blender keeps anatomical names and original rotation orders. 3ds Max Biped uses Character Studio names and uniform ZXY rotations. Both keep metre units and Y up.":
        "“通用 / Blender”保留解剖学名称和原始旋转顺序。“3ds Max Biped”使用 Character Studio 名称和统一的 ZXY 旋转。两者都保持米制单位和 Y 向上。",
    "BVH profile": "BVH 配置",
    "A-pose": "A 姿势",
    "T-pose": "T 姿势",
    "Symmetrical rest pose": "对称静止姿势",
    "Rest pose": "静止姿势",
    "Place at origin": "放置到原点",
    "Export saved camera tracking": "导出已保存的相机追踪",
    "Camera movement scale": "相机移动比例",
    "FBX Compatibility (Maya)": "FBX 兼容性（Maya）",
    "Export blockers and fixes": "导出阻碍与解决方法",
    "Exports the native SOMA skeleton, exact animated surface and synchronized video in a new Blender bundle folder. Keep the files together.":
        "在新的 Blender 打包文件夹中导出原生 SOMA 骨架、精确动画表面和同步视频。请保持文件在一起。",
    "Exports the selected SOMA Native77 skeleton and motion at 30 fps. BVH uses metres and Y up. The optional first frame uses the native rest pose.":
        "以 30 fps 导出所选 SOMA Native77 骨架和动作。BVH 使用米制单位和 Y 向上。可选首帧使用原生静止姿势。",
    "Exports the selected SOMA Native77 skeleton and motion at 30 fps. The optional first frame uses the selected FBX rest pose.":
        "以 30 fps 导出所选 SOMA Native77 骨架和动作。可选首帧使用所选的 FBX 静止姿势。",
    "Exports the selected source skeleton with the chosen FBX rest pose. The matching first animation frame is optional.":
        "使用所选的 FBX 静止姿势导出所选源骨架。匹配的首个动画帧是可选的。",
    "Exports the selected source skeleton. BVH uses metres and Y up. The T-pose is an optional first animation frame.":
        "导出所选源骨架。BVH 使用米制单位和 Y 向上。T 姿势是可选的第一个动画帧。",
    "Export checked people, exact animated surfaces, reference skeletons and every calibrated camera/video. Keeps the original timeline. Mesh caches can be large.":
        "导出勾选人物、精确动画表面、参考骨架以及每个已标定的相机/视频。保留原始时间轴。网格缓存可能很大。",
    "Center each person's first exported frame on world X/Z. Height and travel are preserved. People are centered independently; their relative placement changes.":
        "将每个人物导出的首帧置于世界 X/Z 中心。高度和位移会保留。人物各自独立居中，其相对位置会改变。",
    "Use mirrored left/right rest bones with averaged paired lengths and a straight vertical spine. Animation rotations and timing are retained; changed proportions can move hands and feet. Exported files only.":
        "使用镜像的左右静止骨骼、成对平均长度和笔直的垂直脊柱。保留动画旋转和时间；比例变化可能移动手和脚。仅影响导出文件。",
    "Use the included Blender runtime to write an FBX for Maya and Blender. Unchecked uses the original FBX writer.":
        "使用附带的 Blender 运行时写出适用于 Maya 和 Blender 的 FBX。取消勾选则使用原始 FBX 写出器。",
    "Approximate saved camera movement. 0 fixes the camera center; 1 uses the estimate. This does not change the source animation.":
        "近似已保存的相机移动。0 固定相机中心；1 使用估计值。不会改变源动画。",
    "MAMMA whole scene: body meshes and all cameras": "MAMMA 整场景：身体网格和所有相机",
    # Main window status
    "Cannot save contact-lock timing: ": "无法保存接触锁定时间： ",
    "Contact-lock timing changed. Preview shows the last applied correction. Apply Correction to update the motion and FBX.":
        "接触锁定时间已更改。预览显示上次应用的校正。请应用校正以更新动作和 FBX。",
    "Contact-lock timing saved. Apply Correction to update the motion and FBX.":
        "接触锁定时间已保存。请应用校正以更新动作和 FBX。",
    "Contact-lock timing was not saved. Edit or reset the tracks to retry saving.":
        "接触锁定时间未保存。请编辑或重置轨道后重试保存。",
    "Saving contact-lock timing...": "正在保存接触锁定时间...",
    "Cannot prepare people processing: ": "无法准备人物处理： ",
    "Cannot update linked characters: ": "无法更新关联角色： ",
    "Cannot save Resource Safety: ": "无法保存资源安全设置： ",
    "Cannot export shared scene: ": "无法导出共享场景： ",
    "Cannot load the motion preview. ": "无法加载动作预览。 ",
    "Wait for the video preview to finish opening.": "请等待视频预览打开完成。",
    "Video preview: ": "视频预览： ",
    "Video range: ": "视频范围： ",
    "Preview audio unavailable: ": "预览音频不可用： ",
    "Resource monitor unavailable: ": "资源监视器不可用： ",
    "Could not remove worker request: ": "无法移除工作进程请求： ",
    "Could not save project view: ": "无法保存项目视图： ",
    "Could not save stopped stage: ": "无法保存已停止的阶段： ",
    "Invalid worker event.": "无效的工作进程事件。",
    "Invalid worker message: ": "无效的工作进程消息： ",
    "Processing failed while applying worker output. ": "应用工作进程输出时处理失败。 ",
    "Cannot start the processing engine. Check the app installation.":
        "无法启动处理引擎。请检查应用安装。",
    "Cancelled. Completed stages will be reused next time.":
        "已取消。已完成的阶段下次会复用。",
    "Cancel the current job and close the application?": "要取消当前任务并关闭应用吗？",
    "Complete. Play the result or open the project folder.":
        "完成。可播放结果或打开项目文件夹。",
    "Complete. Total time: ": "完成。总时间： ",
    "Exported: ": "已导出： ",
    "Failed to start": "启动失败",
    "2D analysis complete. View the estimated joints over the video.":
        "2D 分析完成。可在视频上查看估计的关节。",
    "2D observations loaded. Prepare the body model to reconstruct full-body motion.":
        "2D 观测已加载。请准备身体模型以重建全身动作。",
    "Check Person 1 in the People list to reconstruct it.":
        "请在人物列表中勾选人物 1 以重建。",
    "FlowHMR scene placement needs updating. Use Prepare Preview; no AI inference is required.":
        "FlowHMR 场景放置需要更新。请使用“准备预览”；无需 AI 推理。",
    "MAMMA publication is incomplete. Reconstruct again to finish; previous projects were preserved.":
        "MAMMA 发布不完整。请再次重建以完成；之前的项目已保留。",
    "MAMMA camera input setup is available; reconstruction is not integrated yet.":
        "MAMMA 相机输入设置可用；重建尚未集成。",
    "Motion changed while choosing export options. Apply Correction or run Prepare Preview first.":
        "选择导出选项时动作已更改。请先应用校正或运行“准备预览”。",
    "Motion changed while choosing the destination. Apply Correction or run Prepare Preview first.":
        "选择目标位置时动作已更改。请先应用校正或运行“准备预览”。",
    "No current HandFlow preview. Run Reconstruct 3D to infer finger motion.":
        "当前没有 HandFlow 预览。请运行“重建 3D”推断手指动作。",
    "PromptHMR publication is incomplete. Reconstruct again; previous projects were preserved.":
        "PromptHMR 发布不完整。请再次重建；之前的项目已保留。",
    "Showing original SOMA motion. Use Apply Correction to update it.":
        "正在显示原始 SOMA 动作。请使用“应用校正”更新。",
    "Total motion processing time: ": "动作处理总时间： ",
    "SAM 3.1 is optional. Close RGB MoCap and run Setup_SAM31.cmd once. Use Auto Download on the SAM 3.1 row for the public 1.75 GB checkpoint.":
        "SAM 3.1 是可选的。请关闭 RGB MoCap 并运行一次 Setup_SAM31.cmd。可在 SAM 3.1 行使用“自动下载”获取公开的 1.75 GB 检查点。",
    "See the console for details.": "详情请查看控制台。",
    "Prepare the missing GEM-X files in Model Manager.":
        "请在模型管理器中准备缺失的 GEM-X 文件。",
    # Runtime readiness
    "Run install.cmd to prepare PEAR support, then prepare models in Model Manager.":
        "请运行 install.cmd 准备 PEAR 支持，然后在模型管理器中准备模型。",
    "Open Model Manager to download or import.": "请打开模型管理器下载或导入。",
    "Device": "设备",
    "None — use video": "无 — 使用视频",
    "PEAR · Live (Experimental)": "PEAR · 实时（实验性）",
    "MAMMA runtime is not installed. Close the app and run Setup_MAMMA.cmd. See docs/MAMMA.md.":
        "MAMMA 运行时未安装。请关闭应用并运行 Setup_MAMMA.cmd。参见 docs/MAMMA.md。",
    "MAMMA runtime configuration changed. Close the app and run Setup_MAMMA.cmd; other models and projects are preserved.":
        "MAMMA 运行时配置已更改。请关闭应用并运行 Setup_MAMMA.cmd；其他模型和项目会保留。",
    "MAMMA native kernels were built for a different GPU architecture. Run Setup_MAMMA.cmd on this PC.":
        "MAMMA 原生内核是为不同的 GPU 架构构建的。请在此电脑上运行 Setup_MAMMA.cmd。",
    "MAMMA engine or configuration changed. Run Setup_MAMMA.cmd or revalidate the separately configured environment.":
        "MAMMA 引擎或配置已更改。请运行 Setup_MAMMA.cmd，或重新验证单独配置的环境。",
    "The configured MAMMA environment is missing. Its project data was preserved.":
        "已配置的 MAMMA 环境缺失。其项目数据已保留。",
    "PromptHMR runtime is not installed. Close the app and run Setup_PromptHMR.cmd. See docs/models/PROMPTHMR.md.":
        "PromptHMR 运行时未安装。请关闭应用并运行 Setup_PromptHMR.cmd。参见 docs/models/PROMPTHMR.md。",
    "PromptHMR runtime configuration changed. Close the app and run Setup_PromptHMR.cmd.":
        "PromptHMR 运行时配置已更改。请关闭应用并运行 Setup_PromptHMR.cmd。",
    "Choose a character export format and whether to include its mesh. PMX characters also support VMD motion.":
        "选择角色导出格式以及是否包含其网格。PMX 角色还支持 VMD 动作。",
    "Export the current take or all takes of checked people as FBX, BVH or a portable Blender project.":
        "将当前 take 或勾选人物的所有 take 导出为 FBX、BVH 或可移植 Blender 工程。",
    "Multi Level uses the inferred height of each foot contact. This floor value is unused; switch to Flat Ground to edit it.":
        "“多层”使用每个脚部接触的推断高度。此地面值不会被使用；切换到“平地”后可编辑。",
    "Only checked contact types are corrected. Uses the selected ": "仅校正勾选的接触类型。使用所选的 ",
    "Cancelling project save...": "正在取消项目保存...",
    " preview yet. Run Reconstruct 3D to create it.": " 预览。请运行“重建 3D”生成。",
    "RGB MoCap | Motion Workspace": "RGB MoCap | 运动工作区",
    ", Take ": "，Take ",
    ": Apply Correction skipped this take because its base motion is unavailable. Reconstruct it first.":
        "：此 take 的基础动作不可用，已跳过应用校正。请先重建。",
    "Choose the person tracker used by Find person.": "选择“查找人物”使用的人物追踪器。",
    "person": "人物",
    "Blender output": "Blender 输出",
    "Blender project + video (.blend)": "Blender 工程 + 视频 (.blend)",
    "seconds": "秒",
    ". Play the result or open the project folder.": "。可播放结果或打开项目文件夹。",
    " frames": " 帧",
    " files.": " 个文件。",
    " s": " 秒",
    # Menus
    "File": "文件",
    "Help": "帮助",
    "Open Video...": "打开视频...",
    "Open Project...": "打开项目...",
    "Import Character...": "导入角色...",
    "Save Project As...": "项目另存为...",
    "Export...": "导出...",
    "Export Preview...": "导出预览...",
    "Open Project Folder": "打开项目文件夹",
    "Exit": "退出",
    "Check System": "检查系统",
    "Controls": "操作说明",
    "Workspace Controls": "工作区操作说明",
    "Retarget": "重定向",
    "Add Foot Lock Here": "在此添加脚部锁定",
    "Delete Selected Lock": "删除所选锁定",
    "Undo": "撤销",
    "Redo": "重做",
    "Reset This Track to Automatic": "将此轨道重置为自动",
    "Reset All Locks to Automatic": "将所有锁定重置为自动",
    "Rotation": "旋转",
    "No checked person has motion at this time.": "当前没有勾选人物有动作。",
    "Check a person or reconstruct the selected result.": "请勾选人物或重建所选结果。",
    # Model names in Model Manager
    "SAM 3.1 Person Tracking (Optional)": "SAM 3.1 人物追踪（可选）",
    "Person Identity / OSNet": "人物身份 / OSNet",
    "Actor Detection / YOLO": "人物检测 / YOLO",
    "Initial Motion / GVHMR": "初始动作 / GVHMR",
    "Image Features / HMR2": "图像特征 / HMR2",
    "Joint Estimation / ViTPose": "关节估计 / ViTPose",
    "Temporal Refinement / PVA-Net": "时间细化 / PVA-Net",
    "Ankle Refinement / FootMR": "脚踝细化 / FootMR",
    "Foot Keypoints / ViTPose WholeBody": "脚部关键点 / ViTPose WholeBody",
    "Body Model / SMPL-X Neutral": "身体模型 / SMPL-X 中立",
    "Body Model / SMPL Neutral": "身体模型 / SMPL 中立",
    "Motion / FlowHMR latest": "动作 / FlowHMR latest",
    "FlowHMR configuration": "FlowHMR 配置",
    "FlowHMR checkpoint metadata": "FlowHMR 检查点元数据",
    "Body / Hand Features / SAM 3D Body": "身体 / 手部特征 / SAM 3D Body",
    "SAM 3D Body configuration": "SAM 3D Body 配置",
    "SAM Body Geometry / MHR": "SAM 身体几何 / MHR",
    "Scene Camera / VGGT-Omega 512": "场景相机 / VGGT-Omega 512",
    "Body Model / AMASS SMPL-H Neutral": "身体模型 / AMASS SMPL-H 中立",
    "Finger Motion / HandFlow": "手指动作 / HandFlow",
    "HandFlow normalization": "HandFlow 归一化",
    "Hand Features / HaMeR": "手部特征 / HaMeR",
    "HaMeR configuration": "HaMeR 配置",
    "HaMeR mean parameters": "HaMeR 平均参数",
    "Hand Detection / WiLoR YOLO": "手部检测 / WiLoR YOLO",
    "Hand Model / MANO Right": "手部模型 / MANO Right",
    "Motion / ExMR": "动作 / ExMR",
    "ExMR configuration": "ExMR 配置",
    "Body / Hand / Foot Keypoints / Sapiens2 1B": "身体 / 手 / 脚关键点 / Sapiens2 1B",
    "Multi-view Motion / MAMMA": "多视角动作 / MAMMA",
    "MAMMA Surface Landmarks / verts_512": "MAMMA 表面特征点 / verts_512",
    "MAMMA Body / Locked-head SMPL-X Neutral": "MAMMA 身体 / 锁定头部 SMPL-X 中立",
    "MAMMA Masks / SAM 2.1 Hiera Large": "MAMMA 掩码 / SAM 2.1 Hiera Large",
    "MAMMA Person Detection / YOLO12x": "MAMMA 人物检测 / YOLO12x",
    "MAMMA View Matching / OpenCLIP ViT-B-32": "MAMMA 视角匹配 / OpenCLIP ViT-B-32",
    "MAMMA Body Initialization / Locked-head Male": "MAMMA 身体初始化 / 锁定头部男性",
    "MAMMA Body Initialization / Locked-head Female": "MAMMA 身体初始化 / 锁定头部女性",
    "Live Pose / PEAR": "实时姿态 / PEAR",
    "PEAR Person Detection / YOLOv8s": "PEAR 人物检测 / YOLOv8s",
    "PEAR / SMPL-X 2020 + FLAME Geometry": "PEAR / SMPL-X 2020 + FLAME 几何",
    "Scene Gravity / GeoCalib": "场景重力 / GeoCalib",
    "Image Motion / PromptHMR": "图像动作 / PromptHMR",
    "PromptHMR Image Configuration": "PromptHMR 图像配置",
    "Video Motion / PromptHMR": "视频动作 / PromptHMR",
    "PromptHMR Video Configuration": "PromptHMR 视频配置",
    "Moving Camera / DroidCalib": "移动相机 / DroidCalib",
    "Moving Camera / Metric3D ViT-Large": "移动相机 / Metric3D ViT-Large",
    "GEM-X Body Pose": "GEM-X 身体姿态",
    "GEM-X Native77 2D Keypoints": "GEM-X Native77 2D 关键点",
    "GEM-X Native77 Body Motion": "GEM-X Native77 身体动作",
    "GEM-X Body Motion Statistics": "GEM-X 身体动作统计",
    "SOMA-X Neutral Shape": "SOMA-X 中立形状",
    "SOMA-X Template Rig": "SOMA-X 模板骨架",
    "SOMA-X Procedural Transforms": "SOMA-X 程序化变换",
    "SOMA-X Geometry Correctives": "SOMA-X 几何校正",
    "GEM-X Person Detector / YOLOX": "GEM-X 人物检测器 / YOLOX",
    "GEM-X runtime is ready.": "GEM-X 运行时已就绪。",
    "PEAR preview: ": "PEAR 预览： ",
    "Waiting for live tracking…": "正在等待实时追踪…",
    "Tracking current video frame…": "正在追踪当前视频帧…",
}

_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"^Person (\d+)$"), r"人物 \1"),
    (re.compile(r"^(\d+) cameras · common trim$"), r"\1 个相机 · 公共裁剪"),
    (re.compile(r"^(\d+) PEAR cameras · common trim$"), r"\1 个 PEAR 相机 · 公共裁剪"),
    (re.compile(r"^Connected · (\d+) people at this frame$"), r"已连接 · 当前帧 \1 人"),
    (re.compile(r"^Grid Y ([+-]?\d+\.\d+) m \| 20 m \| 0\.25 / 1 m \| Y up$"),
     r"网格 Y \1 m | 20 m | 0.25 / 1 m | Y 向上"),
    (re.compile(r"^Frame (\d+) / (\d+)$"), r"第 \1 / \2 帧"),
    (re.compile(r"^(\d+) people visible \| Shared camera / world$"), r"\1 人可见 | 共享相机 / 世界"),
    (re.compile(r"^(.+) is hidden\. Check it in the People list to show\.$"), r"\1 已隐藏。请在人物列表中勾选以显示。"),
    # Dynamic labels and status lines
    (re.compile(r"^(\d+) people found\. Check people to extract; select a row to preview\.$"),
     r"找到 \1 人。请勾选人物以提取；选中行可预览。"),
    (re.compile(r"^(.+) \| Automatic single-person target \| (\d+) observed frames$"),
     r"\1 | 自动单人目标 | 观测帧 \2"),
    (re.compile(r"^(.+) \| (\d+) observed frames$"), r"\1 | 观测帧 \2"),
    (re.compile(r"^Source ([\d.]+) fps$"), r"源 \1 fps"),
    (re.compile(r"^Source ([\d.]+) \| Play ([\d.]+) fps$"), r"源 \1 | 播放 \2 fps"),
    (re.compile(r"^(.+)  ·  Project loaded  ·  (\d+) frames$"), r"\1  ·  项目已加载  ·  \2 帧"),
    (re.compile(r"^(.+) · Opening video\.\.\.$"), r"\1 · 正在打开视频…"),
    (re.compile(r"^(.+) selected\. Reconstruct this clip or open a (.+) project\.$"),
     r"已选择 \1。请重建此片段或打开 \2 项目。"),
    (re.compile(r"^Video range: ([\d.]+)–([\d.]+) s$"), r"视频范围：\1–\2 秒"),
    (re.compile(r"^([\d.]+) / ([\d.]+) s$"), r"\1 / \2 秒"),
    (re.compile(r"^ · Elapsed (.+)$"), r" · 已用 \1"),
    (re.compile(r"^Last applied: automatic lowering up to ([\d.]+) cm; automatic crouch lift up to ([\d.]+) cm; user lift up to ([\d.]+) cm\.$"),
     r"上次应用：自动降低最多 \1 厘米；自动下蹲抬升最多 \2 厘米；用户抬升最多 \3 厘米。"),
    (re.compile(r"^Elbow pose differs from AI source \(up to ([\d.]+) cm\) after anatomical alignment\.$"),
     r"解剖对齐后，肘部姿势与 AI 源不同（最多 \1 厘米）。"),
    (re.compile(r"^Knee pose differs from AI source \(up to ([\d.]+) cm\) after anatomical alignment\.$"),
     r"解剖对齐后，膝部姿势与 AI 源不同（最多 \1 厘米）。"),
    (re.compile(r"^PEAR: (\d+)/(\d+) models ready$"), r"PEAR：\1/\2 个模型就绪"),
    (re.compile(r"^(.+): (\d+)/(\d+) models ready$"), r"\1：\2/\3 个模型就绪"),
    (re.compile(r"^Warning: (\d+) required models? missing\.$"), r"警告：缺少 \1 个必需模型。"),
    (re.compile(r"^(.+) Models$"), r"\1 模型"),
    (re.compile(r"^(.+) · Needs retarget$"), r"\1 · 需要重定向"),
    (re.compile(r"^(.+) · No saved motion for the selected model$"), r"\1 · 所选模型没有已保存的动作"),
    (re.compile(r"^(.+) has no saved motion in this project\. Use Reconstruct 3D\.$"),
     r"\1 在此项目中没有已保存的动作。请运行“重建 3D”。"),
    (re.compile(r"^(\d+) files\.$"), r"\1 个文件。"),
    (re.compile(r"^(\d+) PEAR camera videos · synchronized starts required · common range (.+)$"),
     r"\1 个 PEAR 相机视频 · 需要同步开始 · 公共范围 \2"),
    (re.compile(r"^(\d+) camera videos loaded\. Common trim applies to every camera; video starts must already be synchronized\. Use synchronized views of the same performance, then Reconstruct 3D\.$"),
     r"\1 个相机视频已加载。公共裁剪应用于每个相机；视频起始必须已同步。请使用同一表演的同步视角，然后运行“重建 3D”。"),
    (re.compile(r"^Insert the A-pose at the first motion frame root position\. The original motion starts one frame later\.$"),
     r"在首个动作帧的根节点位置插入 A 姿势。原始动作会晚一帧开始。"),
    (re.compile(r"^Insert the T-pose at the first motion frame root position\. The original motion starts one frame later\.$"),
     r"在首个动作帧的根节点位置插入 T 姿势。原始动作会晚一帧开始。"),
    (re.compile(r"^Add A-pose before motion$"), r"在动作前添加 A 姿势"),
    (re.compile(r"^Add T-pose before motion$"), r"在动作前添加 T 姿势"),
    (re.compile(r"^Choose the exported FBX reference pose\. A-pose lowers the upper arms to (.+)° below horizontal\. Motion keys keep their original poses\.$"),
     r"选择导出的 FBX 参考姿势。A 姿势将上臂下放至水平线下 \1°。动作关键帧保持其原始姿势。"),
    (re.compile(r"^Choose takes… \((\d+)\)$"), r"选择 take…（\1）"),
)

# Localized prefixes such as "Cannot save project: " followed by a path.
_PREFIXES: tuple[tuple[str, str], ...] = tuple(
    sorted(((key, value) for key, value in ZH.items() if key.endswith(": ")), key=lambda item: -len(item[0]))
)


def _line(text: str) -> str:
    hit = ZH.get(text)
    if hit is not None:
        return hit
    stripped = text.strip()
    left = text[:len(text) - len(text.lstrip())]
    right = text[len(text.rstrip()):]
    if stripped != text:
        hit = ZH.get(stripped)
        if hit is not None:
            return left + hit + right
    for pattern, replacement in _PATTERNS:
        if pattern.match(text):
            return pattern.sub(replacement, text)
    for prefix, translated in _PREFIXES:
        if stripped.startswith(prefix):
            return left + translated + stripped[len(prefix):] + right
    return text


def tr(text: str) -> str:
    """Translate a UI string, including the painted multi-line variants."""
    if not isinstance(text, str) or not text or _CJK.search(text):
        return text
    if "\n" in text:
        whole = ZH.get(text)
        if whole is not None:
            return whole
        lines = [_line(part) for part in text.split("\n")]
        return "\n".join(lines)
    return _line(text)


def _tooltip(text: str) -> str:
    if not text or _CJK.search(text):
        return text
    from .tooltips import plain_tooltip, tooltip_text
    plain = plain_tooltip(text)
    translated = tr(plain)
    if translated == plain:
        return text
    return tooltip_text(translated) if text.lstrip().startswith("<") else translated


def _apply_action(widget: QWidget) -> None:
    if not isinstance(widget, (QMenu, QMenuBar)):
        return
    for action in widget.actions():
        text = action.text()
        translated = tr(text.replace("&", "")) if "&" in text else tr(text)
        if translated != text:
            action.setText(translated)
        for getter, setter in ((action.toolTip, action.setToolTip), (action.statusTip, action.setStatusTip)):
            value = getter()
            if value:
                new = _tooltip(value)
                if new != value:
                    setter(new)


def _apply(widget: QWidget) -> None:
    title = widget.windowTitle()
    if title:
        new = tr(title)
        if new != title:
            widget.setWindowTitle(new)
    for getter, setter in ((widget.toolTip, widget.setToolTip), (widget.statusTip, widget.setStatusTip)):
        value = getter()
        if value:
            new = _tooltip(value)
            if new != value:
                setter(new)
    _apply_action(widget)

    if isinstance(widget, QComboBox):
        for index in range(widget.count()):
            value = widget.itemText(index)
            new = tr(value)
            if new != value:
                widget.setItemText(index, new)
        placeholder = getattr(widget, "placeholderText", None)
        if callable(placeholder):
            value = placeholder()
            new = tr(value) if value else value
            if value and new != value and hasattr(widget, "setPlaceholderText"):
                widget.setPlaceholderText(new)
    elif isinstance(widget, QTabWidget):
        for index in range(widget.count()):
            value = widget.tabText(index)
            new = tr(value)
            if new != value:
                widget.setTabText(index, new)
    elif isinstance(widget, QAbstractSpinBox):
        special = widget.specialValueText()
        if special:
            new = tr(special)
            if new != special:
                widget.setSpecialValueText(new)
        prefix = widget.prefix()
        if prefix:
            new = tr(prefix)
            if new != prefix:
                widget.setPrefix(new)
    elif isinstance(widget, QGroupBox):
        value = widget.title()
        new = tr(value)
        if new != value:
            widget.setTitle(new)
    elif isinstance(widget, QLabel):
        value = widget.text()
        if value and "<" not in value:
            new = tr(value)
            if new != value:
                widget.setText(new)
    elif isinstance(widget, QAbstractButton):
        value = widget.text()
        new = tr(value)
        if new != value:
            widget.setText(new)
    elif isinstance(widget, QLineEdit):
        value = widget.placeholderText()
        new = tr(value) if value else value
        if value and new != value:
            widget.setPlaceholderText(new)
    elif isinstance(widget, QListWidget):
        for index in range(widget.count()):
            item = widget.item(index)
            value = item.text()
            new = tr(value)
            if new != value:
                item.setText(new)


def translate_tree(root: QWidget) -> None:
    _apply(root)
    for child in root.findChildren(QWidget):
        _apply(child)


class _Watcher(QObject):
    def eventFilter(self, obj, event):
        if event.type() == QEvent.Show and isinstance(obj, QWidget):
            QTimer.singleShot(0, lambda widget=obj: translate_tree(widget))
        return False


_watcher: _Watcher | None = None


def _sweep() -> None:
    app = QApplication.instance()
    if app is None:
        return
    for window in app.topLevelWidgets():
        if window.isVisible():
            translate_tree(window)


def install(app: QApplication) -> None:
    """Install the Qt Chinese catalog and the widget translator."""
    global _watcher
    translator = QTranslator(app)
    try:
        path = QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)
    except AttributeError:
        path = QLibraryInfo.location(QLibraryInfo.TranslationsPath)
    if translator.load("qtbase_zh_CN", path):
        app.installTranslator(translator)
    app._zh_translator = translator
    _watcher = _Watcher(app)
    app.installEventFilter(_watcher)
    timer = QTimer(app)
    timer.setInterval(600)
    timer.timeout.connect(_sweep)
    timer.start()
    app._zh_timer = timer
