"""ai-launchers 核心库。

模块划分：
    catalog  - provider 目录装载与命令名推导
    config   - 用户配置 (~/.config/ai-launchers/config.json) 读写
    secrets  - 机密文件 (~/.config/ai-launchers/security.env) 读写
    models   - 联机模型清单刷新
    render   - 启动脚本 / codex config.toml / opencode.json 渲染
    deploy   - 幂等分发到 ~/.bashrc.d/ 与 ~/.bashrc 装载块
    ui       - 纯标准库实现的向导交互
"""

__version__ = "1.0.0"
