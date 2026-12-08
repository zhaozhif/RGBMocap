"""Compact model comparison with recorded input and measurement conditions."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QDesktopServices, QTextOption
from PySide6.QtWidgets import QApplication, QDialog, QHBoxLayout, QPushButton, QTextBrowser, QVBoxLayout
from .motion_tools import MOTION_TOOLS

# exmr-eval-2026-10-22/summary-body.json, clip_01 (210 frames at 30 fps).
# Historical processing-only runs; FlowHMR predates Fast SAM.
# MAMMA: separate 413-frame/three-view manual run (SAM 2.1, VGGT, two people).
# Time includes correction/preview; memory is measured across four inference workers.
BENCHMARKS = {
    'pear': ('5 秒实时视频<br>1 人','中位数 21.43 毫秒/帧<br>p95 23.80 毫秒','1.50','—'),
    'gvhmr': ('7 秒<br>1 个视频', '2 分 01 秒', '5.08', '12.47'),
    'flowhmr': ('7 秒<br>1 个视频', '2 分 49 秒', '14.89', '22.19'),
    'exmr': ('7 秒<br>1 个视频', '1 分 08 秒', '11.32', '19.31'),
    'mamma': ('13.8 秒<br>3 个视频<br>2 人', '11 分 52 秒', '6.47', '9.11'),
    'prompthmr': ('14.1 秒<br>1 个视频<br>2 人', '3 分 56 秒', '4.61', '8.74'),
    'gemx': ('9.8 秒<br>1 个视频<br>1 人', '1 分 44 秒', '3.48', '—'),
}
PROJECT_URLS = {
    'pear':'https://github.com/Pixel-Talk/PEAR',
    'prompthmr': 'https://github.com/yufu-wang/PromptHMR',
    'mamma': 'https://mamma.is.tue.mpg.de/',
    'gvhmr': 'https://github.com/zju3dv/GVHMR',
    'flowhmr': 'https://github.com/flowhmr/flowhmr',
    'exmr': 'https://github.com/twehrbein/ExMR',
    'gemx': 'https://github.com/NVlabs/GEM-X',
}
DESCRIPTIONS = {
    'pear':'实验性支持。追踪和姿态估计可能不稳定。可从单个或多个固定相机视角实时追踪摄像头或视频输入，并预览单人身体和手指骨骼。使用“打开视频”选择同步视频，或通过相机数量槽位和缩略图分配不同的摄像头设备。“开始实时追踪”会先尝试相机对齐（包括单相机）；对齐需要 VGGT 和 GeoCalib。单视角使用估计的身体/深度比例；多视角使用三角测量。若对齐失败或其支持/模型缺失，追踪会从所选相机继续并显示警告，不进行相机融合或对齐后的脚部锁定。可使用“相机对齐”重试。固定骨骼长度只校准一次；“重置骨骼”会根据显示姿势重新校准，然后再次对齐相机。“世界位置”默认开启；关闭时固定骨盆平移但保留旋转。不会为每个实时帧计算身体网格。在视频下方的表格中选择摄像头可进行图像预览而无需加载 PEAR；点击“开始实时追踪”尝试对齐并开始追踪。开始和相机对齐期间采集保持连接；模型加载或对齐时已打开的视频可继续播放。视频请选择“无”。“停止”会释放模型和摄像头。使用 YOLOv8s 人物检测；检测框会影响最终姿势。旋转和 One Euro 滤波对两种来源都生效。One Euro 滤波有独立的“骨骼旋转”和“世界位置”复选框，默认均开启，共用“滤波强度”。位置滤波复选框与“世界位置”移动开关相互独立。滤波可减少抖动，但会带来与运动相关的延迟，且不增加推理。定位从所选帧开始；播放期间滤波持续进行。对齐成功后，默认开启的轻量“脚部锁定”会以平滑的因果过渡稳定低而慢的脚，保持固定长度和踝/趾方向。达到极限或地面估计错误仍可能残留滑动。此实时模式不支持“查找人物”、录制、离线动作校正、重定向或动作导出。单视角骨盆放置假设相机固定。相机对齐会估计背景重力、相机位置、比例和地面；这些不是测量标定，脚仍可能滑动。输入变化和“重置骨骼”会触发重新对齐。移动实际相机后，请再次点击“相机对齐”。摄像头到达时间配对是近似的，不是硬件同步。支持文件已包含在 install.cmd 和 update.cmd 中，复用共享运行时，不升级其软件包，也不需要 CUDA 编译器。请在模型管理器中准备检查点和已注册的 SMPL-X 2020/FLAME 几何包。参见 docs/models/PEAR.md。',
    'prompthmr': '从一个视频中一起重建多个人物。在我们的主观测试中，它可能给出更准确的相对位置和交互，但整体动作质量低于 ExMR。接触、深度和穿插仍可能出错。“固定相机”是默认选项；可选的“移动相机”使用带掩码的 DroidCalib + Metric3D，需要单独的相机构建和两个额外模型。估计的追踪/比例可能漂移。“人物数量”默认为 2；0 表示自动检测，最多 8。无需“查找人物”。“交互提示”默认开启；关闭时遵循官方默认视频路径。身体动作使用 SMPL-X。不进行手指追踪；未追踪的手指使用固定中立姿势。支持常用的可选脚/手接触校正、重定向以及 FBX/BVH/Blender 导出。需要 Setup_PromptHMR.cmd 和单独的权重。非商业科研许可。参见 docs/models/PROMPTHMR.md。',
    'mamma': '从两个或多个同步的固定相机视频重建同一表演中的一人或多人。没有固定的相机数量上限；实际容量取决于可用内存和显存。自动检测人物；无需“查找人物”。使用 SAM 2.1 掩码和 FP32 特征点。自动相机在 3D 拟合前结合 VGGT-Omega 放置和 GeoCalib 背景重力；手动标定会跳过两者。GeoCalib 使用基础 Flow 支持叠加层和模型管理器中的共享检查点。重力不可靠时需要手动标定或更清晰的视角；它不会回退到以人物作为垂直参考。身体和手指动作、原始结果以及接触校正结果都会保留。最适合相互补充的视角；遮挡和糟糕的掩码可能导致错误。比单视频方法慢。需要单独的 Setup_MAMMA.cmd 运行时和已注册的限制使用模型。参见“模型管理器 > 运行时设置”和 docs/MAMMA.md。',
    'gvhmr': '在我们的测试中整体动作质量最低，但对后空翻等不常见姿势有时更好。'
             '没有原生手指追踪。可选的 HandFlow 添加手指动作；FootMR 细化脚踝，HTD 细化身体动作。这些都会增加处理时间。',
    'flowhmr': '速度较慢，但在我们的测试中整体动作质量最好。无需单独的手部插件即可追踪身体和手指。动作生成使用 256 查询注意力批次，采用 FP32 和完整时间上下文，可降低显存占用，尤其是长片段。Fast SAM 提供独立的自适应批处理、GPU 手部裁剪和默认开启的 4 帧手部采样。四帧手部会插值中间特征：测试在批量 16 时将热特征时间减少 41–49%，分配显存从 5.43 降至 4.21 GiB，但手指精度、身体/手腕动作和自动接触可能改变。关闭它可逐帧推断手部。“自动”选择 1–16 个空间帧；“低内存”使用一帧并保留手部采样。整体任务收益会因加载时间占主导而有所不同。查询大小、手部间隔、批量和 OOM 重试会显示在控制台和 CMD 中。可选的“细化相机旋转”仅改变相机显示。参见 docs/models/FLOWHMR.md。',
    'exmr': '通常较快，在我们的测试中动作质量良好。适合作为首次尝试。无需单独的手指插件即可一起追踪身体和手指。可选的“细化相机旋转”会验证基于背景的小幅校正，仅用于相机显示；源动作不变。',
    'gemx': '在我们的测试中，GEM-X 处理片段速度较快，但整体动作质量相对较低。请在 Windows 上使用一个固定相机视频，并裁剪到 60 秒以内。GEM-X 会自动选择一个主要人物，并在 SOMA Native77 骨架上以 30 fps 重建身体和手指动作。动作校正支持在 Native77 骨骼和表面上编辑脚部和手部接触。可将所选 Native77 骨架动作导出为 FBX 或 BVH，将表面和视频导出为 Blender 打包，或将动作重定向到导入的角色。原生源不使用 SMPL 模型。安装 install.cmd 后运行 Setup_GEMX.cmd，然后在模型管理器中准备其公开资源。复用 ExMR Python 及隔离的推理包。参见 docs/models/GEMX.md。',
}


DESCRIPTIONS['flowhmr'] += (' 可选的 HaMeR 手指细化旨在提升手指追踪精度，默认关闭。它使用 ExMR 手部裁剪和高斯旋转平滑，而不是 ExMR 学习的 HandMR 推理。仅替换手指；无效裁剪会保留 FlowHMR 的手部。速度更慢，且仍可能抖动。启用它也会启用 Fast SAM 和 4 帧手部采样；HaMeR 本身逐帧处理。共享的 HaMeR/MANO 文件在模型管理器中准备，由现有的 ExMR 运行时执行此步骤。修改后请重新运行“重建 3D”。')


GUIDE_LABELS = {'pear': 'PEAR · 实时（实验性）'}


def guide_html(selected):
    descriptions = ''.join(
        f'<p><b>{GUIDE_LABELS.get(key, tool.label)}</b> &nbsp; <a href="{PROJECT_URLS[key]}">原始项目</a><br>'
        f'{DESCRIPTIONS[key]}</p>' for key, tool in MOTION_TOOLS.items())
    rows = ''.join(
        ('<tr bgcolor="#303f50">' if key == selected else '<tr>') +
        f'<td><b>{GUIDE_LABELS.get(key, MOTION_TOOLS[key].label)}</b></td>' +
        ''.join(f'<td>{value}</td>' for value in values) + '</tr>'
        for key, values in BENCHMARKS.items())
    return """<html><head><style>
body { font-size:12px; } h3 { margin-top:15px; } a { color:#8ed2ff; }
th { text-align:left; background-color:#333333; } td, th { padding:7px; }
</style></head><body>
<h3>选择模型</h3>
<p>以下是我们根据测试视频得出的主观观察，并非通用排名或精度基准。
如果某个动作看起来不对，可以尝试其他模型。</p>""" + descriptions + """
<p><b>查找人物</b>为 ExMR、FlowHMR 和 GVHMR 提供可选的 SAM 3.1 追踪。先使用 <code>person</code> 提示，并可选地在标记预览中点击人物以保留其轨迹。请运行一次 Setup_SAM31.cmd，并在模型管理器中准备公开的 FP16 权重。参见 docs/models/SAM31.md。</p>
<p>“文件 &gt; 导出”为 SMPL 源动作提供 FBX、BVH 和可移植 Blender 工程。MAMMA 还提供整场景 Blender 打包。GEM-X 提供 Native77 的 FBX、BVH 和 Blender 导出。请保持导出的视频/网格文件夹在一起。</p>
<p><b>资源安全</b>默认在“资源模式”下方开启。开启时保留低内存停止和 PyTorch 显存分配限制。关闭会绕过这些限制；自动批处理、受支持的低内存路径和实际的分配错误处理仍会生效。该偏好保存在本地，与项目分开。PEAR 会继承它，同时隐藏其离线资源控件。详情参见 docs/PERFORMANCE.md。</p>
<h3>记录的处理时间与内存</h3>
<table width="98%" border="0" cellspacing="1" cellpadding="7">
<tr><th>模型</th><th>输入</th><th>处理时间</th><th>峰值显存（GiB）</th><th>峰值内存（GiB）</th></tr>""" + rows + """</table>
<p>测试电脑：RTX 5090 32 GB · Ryzen 9 9950X · 96 GB 内存。</p>
<p>GVHMR：开启 HTD + FootMR + HandFlow。FlowHMR：原始 SAM；如今的 Fast SAM 可能
更快。这三个模型使用同一个七秒片段；其时间不含追踪、应用内校正和预览/导出。</p>
<p>MAMMA 使用不同片段：三个同步视频，尺寸缩放到 1920×1080 以内，两个人，30 fps 共 413 帧。
其时间包含准备、校正和预览；内存覆盖掩码、特征点、VGGT 和 3D 拟合。这不是直接的速度对比。
该行早于直接 SAM 视频输入。新的配对四视角测试跳过了中间 RGB PNG，将掩码阶段时间缩短
17–21%，内存/显存几乎不变，掩码完全相同；这不是整体任务加速。参见 docs/MAMMA.md 和 docs/PERFORMANCE.md。</p>
<p>PromptHMR 使用 30 fps 的 422 帧、一个固定相机视频和两个人，开启交互提示和应用内校正。
时间包含追踪、原生推理、后优化、校正和预览/骨骼准备；写出公开 FBX 文件不计入。
其峰值预留 CUDA 内存为 7.83 GiB。它使用的片段与较早的三模型测试不同。</p>
<p>PEAR 是实时预览，不是完整片段重建。该行测量预热后的固定长度骨骼工作进程，不含模型启动、GUI 和相机采集。
最大处理时间为 160.31 毫秒；可见应用在五秒内呈现了 150 个配对帧。启动约需 34 秒。该行未单独记录峰值内存。
范围与限制参见 docs/models/PEAR.md。这与离线处理时间不能直接比较。</p>
<p>GEM-X 使用单独的 294 帧固定相机片段。其时间包含模型校验、视频准备、推理和 SOMA 网格评估。本次运行未记录峰值内存。</p>
<p>显存是 PyTorch 分配的峰值内存，不是 GPU 总占用。ExMR/FlowHMR/GVHMR 的内存是
峰值私有内存；MAMMA/PromptHMR 的内存是工作进程峰值工作集。较早的四模型
测量早于最新的低内存改动。这些不是最低要求。
结果因输入和电脑而异。</p>
<p>离线重建模型提供脚部和手部接触的动作校正。它在姿态估计后减少滑动。</p></body></html>"""


class ModelGuideDialog(QDialog):
    def __init__(self, parent, selected):
        super().__init__(parent)
        self.setWindowTitle('动作模型指南')
        self.setMinimumSize(360, 260)
        area = self.screen().availableGeometry()
        self.resize(min(740, max(360, area.width()-80)),
                    min(540, max(260, area.height()-100)))
        layout = QVBoxLayout(self)
        self.browser = QTextBrowser()
        self.browser.setAccessibleName('动作模型说明与短视频基准')
        self.browser.setStyleSheet('QTextBrowser { font-family:"' + QApplication.font().family() + '"; font-size:12px; padding:6px; }')
        self.browser.setWordWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
        self.browser.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.browser.setTextInteractionFlags(Qt.TextBrowserInteraction)
        self.browser.setOpenLinks(False)
        self.browser.setOpenExternalLinks(False)
        self.browser.anchorClicked.connect(QDesktopServices.openUrl)
        self.browser.setHtml(guide_html(selected))
        layout.addWidget(self.browser)
        actions = QHBoxLayout(); actions.addStretch()
        close = QPushButton('关闭'); close.clicked.connect(self.accept)
        close.setToolTip('关闭模型指南。')
        actions.addWidget(close); layout.addLayout(actions)
