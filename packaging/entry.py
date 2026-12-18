"""PyInstaller 的入口脚本：等价于 ``stripe-label`` 命令（不带参数就是打开界面）。"""

import sys

from stripe_label.cli import main

sys.exit(main())
