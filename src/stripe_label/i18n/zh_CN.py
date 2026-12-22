# -*- coding: utf-8 -*-
"""中文界面文案。键集合必须与 en.py 完全一致（tests/test_i18n.py 锁住）。"""

TEXTS = {
    # 菜单 / 工具栏
    "menu_file": "文件",
    "menu_help": "帮助",
    "act_open_folder": "打开图像文件夹…",
    "act_open_project": "打开项目文件…",
    "act_save": "保存",
    "act_save_next": "保存并下一张",
    "act_auto_batch": "批量自动初值…",
    "act_guide": "标注指南",
    "act_about": "关于",
    "act_exit": "退出",
    "lbl_definition": "中心定义",
    "lbl_language": "语言",
    # 文件面板
    "files_title": "文件 {done}/{total}",
    "files_all_reviewed": "—— 全部已复核",
    "files_all": "全部",
    "files_pending": "未复核",
    "files_done": "已复核",
    "files_search": "搜索…",
    "files_legend": "✓ 已复核 · ● 已标未复核 · ○ 无标注",
    # 状态栏
    "status_saved": "已保存 → {path}",
    "status_alerts": "告警 {n}",
    "status_index": "第 {i}/{total} 张 · {name}",
    "status_unsaved": "未保存",
    "status_reviewed": "已复核",
    # 主视图角标与提示
    "view_pos": "列 {x} · y {y} · {z}×",
    "profile_fit": "对比度 {contrast:.0f} · 半高宽 {fwhm:.1f} 行",
    "hint_no_selection": "未框选：主视图里左键拖动框选",
    "hint_deleted": "已删除 {n} 列（Ctrl+Z 撤销）",
    "hint_invalidated": "已标无效 {n} 列",
    "hint_restored": "已恢复 {n} 列",
    "hint_copied": "已复制上一帧（差 >2 px 的列 {n}，黄色提示）",
    "hint_no_prev": "没有上一帧标注",
    "hint_refit": "重算 {n} 列",
    "hint_retrack": "已从列 {seed} 重新跟踪",
    "hint_no_seed": "种子列没有值：先在正确位置 Ctrl+单击",
    "hint_extended": "已扩展到整条条纹",
    "hint_already_full": "已经是全宽",
    "hint_narrow": "窄范围标注：按 E 扩展到整条条纹",
    "hint_smoothed": "平滑 {n} 列",
    "hint_line_fill": "已按两端补直线",
    "hint_interpolated": "已按控制点连线",
    "hint_need_points": "控制点少于 2 个",
    "hint_cut": "已断开 {n} 段连线，两端的控制点保留（Ctrl+Z 撤销）",
    "hint_no_link": "选区里没有控制点之间的连线：在断开处两端各设一个控制点，再框选中间那一段",
    "hint_auto": "自动初值（{mode}）",
    "hint_auto_oldgt": "没检测到条纹：现在显示的是参照旧标注的线，必须逐段校正后再接受",
    "hint_loaded": "已加载已保存标注",
    # 对话框
    "dlg_open_folder_title": "选择图像文件夹",
    "dlg_labels_title": "选择标注保存文件夹",
    "dlg_labels_hint": "标注将存到这里，与图像同名镜像（默认：图像文件夹同级的 labels）",
    "dlg_annotator_title": "标注人",
    "dlg_annotator_label": "姓名（记入每张图的元数据，用于多人合并统计）：",
    "dlg_open_project_title": "打开项目文件",
    "dlg_project_filter": "项目文件 (*.stripelabel.json)",
    "dlg_help_title": "标注指南",
    "dlg_about_title": "关于 stripe-label",
    "dlg_about_body": "stripe-label {version}\n半自动激光条纹中心线标注工具\n自动初值 + 人工细微校正\n许可证：MIT",
    "msg_no_images": "该文件夹下没有图像（支持 jpg/jpeg/png/bmp/tif）",
    "msg_project_error": "项目文件读不了：{err}",
    "msg_auto_batch_done": "批量自动初值完成：{done} 张，跳过 {skipped} 张，没找到条纹 {failed} 张",
    "msg_auto_batch_title": "批量自动初值",
    "msg_loading": "装载中…",
    "msg_loading_name": "装载中… {name}",
    "status_busy": "处理中…",
    "status_saving": "保存中…",
    "status_output": "标注文件 → {path}",
    "status_save_failed": "保存失败（改动还在内存里，按 Ctrl+S 重试）：{err}",
    "status_load_failed": "装载失败：{err}",
    "status_save_denied": "保存被拒绝：系统不让本程序往标注目录写文件。{what}\n{err}",
    "status_save_denied_kept": "改动还在内存里，不要关闭窗口；按 Ctrl+S 可以重试。",
    "status_save_denied_recovered": "这份标注已暂存到 {path}，下次打开项目时会提示恢复。",
    "status_saved_to_recovery": "标注目录写不进去，这一张的改动已暂存到：\n{path}\n\n下次打开这个项目时会提示恢复。",
    "msg_unwritable_title": "标注目录现在写不进去",
    "msg_unwritable_body": "下面这个目录现在不能新建文件，标注存不进去：\n{dirs}\n\n{hint}",
    "hint_low_integrity": "原因：本程序正以 Windows 的\"低完整性\"级别运行（程序所在的文件夹多半被沙箱类软件这样标记过），这种进程写不进普通文件夹。\n关闭本程序，在命令提示符里对程序文件执行\nicacls 程序文件路径 /setintegritylevel M\n（提示拒绝访问时先执行 icacls 程序文件路径 /grant \"%USERNAME%:(WO)\"），然后重新启动。",
    "hint_unwritable_generic": "检查它是不是只读、被别的程序占用，或者当前用户没有写入权限。",
    "msg_recovery_title": "恢复上次没存上的标注",
    "msg_recovery_body": "有 {n} 张标注上次没能写进标注目录，已经暂存在\n{folder}\n\n现在恢复进标注目录吗？选\"否\"则继续保留暂存，下次打开时再问。",
    "msg_recovery_done": "已恢复 {n} 张标注。",
    "msg_recovery_failed": "有 {n} 张标注没能恢复（标注目录还是写不进去），暂存副本保留着。",
    "status_empty_label": "这张图还没有任何有效列：在正确位置 Ctrl+单击 设点（或点 3 个后按 I 连线），再按空格",
    "status_already_saved": "没有未保存的改动",
    "hint_alert_at": "列 {x} 有告警：看一眼，再按一次空格接受",
    "hint_auto_none": "没有找到条纹：Ctrl+单击 设点，框选后 Shift+F 重新跟踪",
    "dlg_labels_path_label": "标注保存到这个文件夹（与图像同名镜像；可以是不存在的新文件夹）：",
    "dlg_browse": "浏览…",
    "act_aip": "自动初值参数…",
    "dlg_aip_title": "自动初值参数",
    "dlg_aip_intro": "这些数值决定自动初值找不找得到条纹。默认值是为 1920×1080、条纹半高宽 9–12 行、峰值饱和的图调的；条纹偏暗、偏粗、偏细，或者分辨率差别大时在这里改。改完写进项目文件。",
    "dlg_aip_measured": "当前列量到：对比度 {contrast:.0f} · 半高宽 {fwhm:.1f} 行",
    "dlg_aip_no_measure": "当前列没有量到亮带。把一段条纹放到主视图中间、在条纹上单击，这里会显示它的对比度和半高宽，配方按钮才能用。",
    "aip_min_contrast": "对比度下限 min_contrast",
    "aip_min_contrast_tip": "亮带的对比度（峰值减背景，0–255）低于它就不当成条纹。默认 140；条纹偏暗时调到对比度的六成。",
    "aip_prominence": "找峰突出度 prominence",
    "aip_prominence_tip": "找峰的突出度门限。默认 60；条纹偏暗时调到对比度的四分之一。",
    "aip_max_fwhm": "半高宽上限 max_fwhm（行）",
    "aip_max_fwhm_tip": "候选亮带比它宽就直接丢弃。默认 24；条纹偏粗时调到半高宽的 2.5 倍。",
    "aip_wide_fwhm": "宽带线 wide_fwhm（行）",
    "aip_wide_fwhm_tip": "比它宽的候选加罚分（压弧光的饱和宽亮带）。默认 16；条纹偏粗时调到半高宽的 1.5 倍。",
    "aip_thin_fwhm": "细线线 thin_fwhm（行）",
    "aip_thin_fwhm_tip": "比它窄的候选加罚分（压镜面反射的细线）。默认 2.5；条纹很细时设 0。",
    "aip_fit_radius": "拟合半窗口 fit_radius（行）",
    "aip_fit_radius_tip": "逐列拟合时取中心上下各多少行。默认 14；条纹偏粗时调到半高宽的 1.5 倍。",
    "aip_refit_radius": "重算半窗口 refit_radius（行）",
    "aip_refit_radius_tip": "按 F 重算时取当前位置上下各多少行。默认 8；条纹偏粗时调到半高宽。",
    "btn_aip_defaults": "恢复默认",
    "btn_aip_recipe_dim": "按偏暗配方",
    "btn_aip_recipe_thick": "按偏粗配方",
    "btn_aip_recipe_thin": "细线：不惩罚",
    "dlg_aip_invalid": "数值不合法：{err}",
    "hint_aip_saved": "自动初值参数已写入项目文件",
    "msg_crashed": "程序遇到错误：{err}\n\n详细信息已写到 {log}",
    "err_aip_object": "auto_init 必须是一个对象（键值对）",
    "err_aip_unknown": "auto_init 里有不认识的参数 {unknown}；可以设的是 {allowed}",
    "err_aip_number": "auto_init.{name} 必须是有限数字，现在是 {value}",
    "err_aip_integer": "auto_init.{name} 是行数，必须是整数，现在是 {value}",
    "err_aip_positive": "auto_init.{name} 必须大于 0",
    "err_aip_wide_lt_max": "auto_init 需要 0 < wide_fwhm < max_fwhm",
    "err_aip_thin_lt_wide": "auto_init 需要 0 ≤ thin_fwhm < wide_fwhm（thin_fwhm 设 0 表示不惩罚细带）",
    "err_aip_fit_min": "auto_init.fit_radius 至少 4，refit_radius 至少 2（单位是行）",
    "err_aip_max_lt_fit": "auto_init.max_fwhm 要小于 2×fit_radius，否则半高交点会落在拟合窗口之外",
    "dlg_ok": "确定",
    "dlg_cancel": "取消",
    "dlg_project_save_as": "项目文件另存为",
    "btn_open_existing": "打开已有项目",
    "btn_new_project": "另存新项目",
    "msg_project_exists": "这个图像文件夹已经有项目文件：\n{path}\n\n打开它，还是另存一个新项目？（多人分工、换标注目录时另存）",
    "msg_project_overwrite": "项目文件已存在，覆盖它？\n{path}",
    "msg_project_save_failed": "项目文件写不进去：\n{path}\n\n原因：{err}\n\n请另选一个位置保存。",
    "msg_auto_batch_canceled": "批量自动初值已取消：完成 {done} 张，跳过 {skipped} 张，没找到条纹 {failed} 张",
    # 指南（长文本）
    "guide_body": (
        "<h3>每张图的循环：看 → 修 → 空格</h3>"
        "<p>标注范围是<b>整条条纹</b>（两边的直线段也算）；被弧光或飞溅盖住、看不出中心的列标为无效。</p>"
        "<p><b>① 看（10 秒）</b>：主视图里从左到右扫一遍，绿线是不是贴着白色亮带的正中间（滚轮缩放，方向键平移）。</p>"
        "<p><b>② 修——常用操作</b>：</p>"
        "<table>"
        "<tr><td>一小段不准</td><td>左键拖框选 → <b>F</b>（原位置附近重算）</td></tr>"
        "<tr><td>个别几列不对</td><td>在正确位置 <b>Ctrl+单击</b></td></tr>"
        "<tr><td>一段弧线形状不对</td><td>沿正确位置 Ctrl+单击 点 3–5 个（新点自动和两边的点连起来）→ 框选 → <b>I</b> 整段重连</td></tr>"
        "<tr><td>条纹中间断开</td><td>断开处两端各 Ctrl+单击 一个控制点 → 框选中间那一段 → <b>B</b> 断开（只删这一段线，两端的点保留）</td></tr>"
        "<tr><td>整段跟丢了</td><td>先 Ctrl+单击 一处正确位置 → 框选跑偏段 → <b>Shift+F</b> 从那里重新跟踪</td></tr>"
        "<tr><td>一整段不要了</td><td>框选 → <b>Delete</b>（=标无效；Ctrl+Z 撤销）</td></tr>"
        "<tr><td>改错了</td><td><b>Ctrl+Z / Ctrl+Y</b></td></tr>"
        "</table>"
        "<p><b>③ 接受</b>：<b>空格</b>。有告警时第一次按只跳到告警处，再按一次才保存进下一张。</p>"
        "<p><b>④ 下一张</b>：空格自动进下一张；相邻帧几乎一样时先按 <b>C</b> 复制上一帧。</p>"
        "<h3>更多</h3>"
        "<ul>"
        "<li><b>连线</b>：控制点之间自动连成线，线经过的列都算标了，不用逐列标。"
        "一张图里只有孤立的点、还没连成线时：框选 → <b>I</b> 一次全部连上，再把条纹断开的地方按 <b>B</b> 断开</li>"
        "<li>平移：方向键 / 中键拖动（没有选区时）；缩放：滚轮（以鼠标位置为中心），"
        "0=整图适配，1/2/3=4/8/16 倍；换一张图会回到整图</li>"
        "<li>左下缩略图：白框是主视图此刻看到的范围，在缩略图上单击或按住拖动可把主视图移过去</li>"
        "<li>挪选区：Shift+↑/↓ 整体 1 px，Ctrl+Shift+↑/↓ 0.1 px，选区内中键拖动；X 取消选区</li>"
        "<li>右键拖过=标无效，Ctrl+右键拖过=恢复；T 平滑选区，L 两端补直线</li>"
        "<li>E 扩展到整条条纹；O 参照旧标注；K 另两种定义参考线；G 亮度显示；N 下一个告警</li>"
        "<li>自动初值找不到线、或孔洞很多：工具栏 <b>自动初值参数…</b>，按量到的对比度和半高宽选配方</li>"
        "<li>D/A 下一张/上一张；U 下一张未复核；文件列表单击直接跳转；Ctrl+S 只保存</li>"
        "</ul>"
        "<h3>约定</h3>"
        "<p>自动操作（重算、重跟踪、沿用上一帧、扩展）不会覆盖人工设的值和控制点；"
        "你改过的列记为 manual，自动算的记为 auto，连线插出来的记为 interp，"
        "人删掉的列（Delete、右键标无效、B 断开）记为 cut——不会被连线或重算填回来。元数据里逐列可查。</p>"
    ),
}
