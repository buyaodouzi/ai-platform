"""harness 模块：LangGraph 推理循环 + 工具宿主（agent 执行引擎）。

这是「每用户一个 Pod」架构里 harness-runtime 的雏形。
P0 阶段以模块形式整合进 AI-Platform 控制面（复用鉴权/会话表），
P1 需要每用户独立容器时，再把本模块抽成独立 harness-runtime 镜像。
"""
