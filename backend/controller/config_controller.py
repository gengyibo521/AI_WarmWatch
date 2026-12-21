"""
暖守 · 配置路由
===============
检测参数配置（持久化到数据库）、报警通道配置。
"""

from . import state as module_state


def register_routes(app):
    @app.get("/api/config")
    async def get_config():
        """获取当前保存的检测配置"""
        try:
            cfg = module_state.database.get_config()
            return {"status": "ok", "config": cfg}
        except Exception as e:
            return {"status": "error", "message": str(e)}

    @app.post("/api/config")
    async def save_config(data: dict):
        """保存检测配置（持久化到数据库 + 运行时更新）"""
        # 持久化到数据库
        try:
            module_state.database.save_config(data)
        except Exception as e:
            return {"status": "error", "message": str(e)}

        # 运行时更新 FallDetector
        if module_state.fall_detector:
            if "hip_speed_threshold" in data:
                module_state.fall_detector.hip_speed_threshold = float(data["hip_speed_threshold"])
            if "height_drop_threshold" in data:
                module_state.fall_detector.height_drop_threshold = float(data["height_drop_threshold"])
            if "trigger_score" in data:
                module_state.fall_detector.trigger_score = float(data["trigger_score"])

        return {"status": "ok", "message": "配置已保存"}

    @app.get("/api/config/alert")
    async def get_alert_config():
        """获取当前报警通道配置（仅暴露是否已配置）"""
        try:
            cfg = module_state.database.get_alert_config()
            safe = {
                "dingtalk_webhook": bool(cfg.get("dingtalk_webhook", "")),
                "wechat_webhook": bool(cfg.get("wechat_webhook", "")),
                "alert_phone": bool(cfg.get("alert_phone", "")),
                "sms_api_key": bool(cfg.get("sms_api_key", "")),
            }
            return {"status": "ok", "config": safe}
        except Exception as e:
            return {"status": "error", "message": str(e)}

    @app.get("/api/config/alert/full")
    async def get_alert_config_full():
        """获取完整的报警通道配置（含实际值，用于前端表单回填）"""
        try:
            cfg = module_state.database.get_alert_config()
            return {"status": "ok", "config": cfg}
        except Exception as e:
            return {"status": "error", "message": str(e)}

    @app.post("/api/config/alert")
    async def save_alert_config(data: dict):
        """保存报警通道配置，自动更新 Alerter 运行时配置"""
        try:
            module_state.database.save_alert_config(data)
            cfg = module_state.database.get_alert_config()
            module_state.alerter.dingtalk_webhook = cfg.get("dingtalk_webhook", "")
            module_state.alerter.wechat_webhook = cfg.get("wechat_webhook", "")
            module_state.alerter.phone_number = cfg.get("alert_phone", "")
            module_state.alerter.sms_api_key = cfg.get("sms_api_key", "")
            return {"status": "ok", "message": "报警配置已保存"}
        except Exception as e:
            return {"status": "error", "message": str(e)}
