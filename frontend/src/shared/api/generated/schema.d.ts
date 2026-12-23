export interface paths {
    "/api/v1/health": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** 健康检查 */
        get: operations["health_api_v1_health_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/i18n/translate": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** 批量翻译界面文本 */
        post: operations["translate_api_v1_i18n_translate_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/auth/me": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** 读取登录状态 */
        get: operations["auth_status_api_v1_auth_me_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/auth/setup": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** 首次创建管理员账号 */
        post: operations["setup_api_v1_auth_setup_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/auth/reset": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * 忘记密码：直接重置账号与密码
         * @description 本机自助重置：不收旧密码/验证码/恢复码，也不签发会话。
         */
        post: operations["reset_api_v1_auth_reset_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/auth/login": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** 账号密码登录 */
        post: operations["login_api_v1_auth_login_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/threads": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** 会话列表（搜索 + 分页；all=true 时一次返回全量，置顶优先） */
        get: operations["list_threads_api_v1_threads_get"];
        put?: never;
        /** 新建会话 */
        post: operations["create_thread_api_v1_threads_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/threads/{thread_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** 会话详情 */
        get: operations["get_thread_api_v1_threads__thread_id__get"];
        put?: never;
        post?: never;
        /** 软删会话（列表不再返回） */
        delete: operations["delete_thread_api_v1_threads__thread_id__delete"];
        options?: never;
        head?: never;
        /** 重命名 / 置顶 */
        patch: operations["update_thread_api_v1_threads__thread_id__patch"];
        trace?: never;
    };
    "/api/v1/threads/reorder": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * 重排会话顺序（左栏拖动排序）
         * @description 按传入顺序重写 sort_index。整份列表一起传，重编号后顺序才是确定的。
         */
        post: operations["reorder_threads_api_v1_threads_reorder_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/threads/bulk-delete": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * 批量软删会话（左栏「批量清理」）
         * @description 一次请求删一批：列表是分页拉的，逐个 DELETE 要发 N 次、失败半途还会留下半成品状态。
         */
        post: operations["bulk_delete_threads_api_v1_threads_bulk_delete_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/threads/{thread_id}/files": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** 会话素材列表 */
        get: operations["list_files_api_v1_threads__thread_id__files_get"];
        put?: never;
        /** 上传素材（单文件 file / 多文件 files） */
        post: operations["upload_files_api_v1_threads__thread_id__files_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/files/{file_id}/recognize": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * 重试识别（图片 OCR / 音视频转写）
         * @description 识别失败后的重试入口：模型没下下来、机器临时忙不过来时，不必删了重传。
         */
        post: operations["recognize_file_api_v1_files__file_id__recognize_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/files/{file_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        /** 删除素材（软删 + 移入 data/trash） */
        delete: operations["delete_file_api_v1_files__file_id__delete"];
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/dictation": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** 录音转文字（本地 faster-whisper） */
        post: operations["dictation_api_v1_dictation_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/threads/{thread_id}/runs/stream": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** 发起任务（SSE） */
        post: operations["stream_run_api_v1_threads__thread_id__runs_stream_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/runs": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** 运行列表（可按会话/状态过滤） */
        get: operations["list_runs_api_v1_runs_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/threads/{thread_id}/runs": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** 会话运行列表 */
        get: operations["list_thread_runs_api_v1_threads__thread_id__runs_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/runs/{run_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** 运行详情 */
        get: operations["get_run_api_v1_runs__run_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/runs/{run_id}/cancel": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** 取消运行（中断任务并推送 run.cancelled，重复调用幂等） */
        post: operations["cancel_run_api_v1_runs__run_id__cancel_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/runs/{run_id}/retry": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** 重试运行（同会话同任务消息新建 run，SSE 返回） */
        post: operations["retry_run_api_v1_runs__run_id__retry_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/runs/{run_id}/events": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** 运行事件回放（JSON） */
        get: operations["list_run_events_api_v1_runs__run_id__events_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/runs/{run_id}/events/stream": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** 运行事件回放（SSE，支持 Last-Event-ID 断线续传） */
        get: operations["stream_run_events_api_v1_runs__run_id__events_stream_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/threads/{thread_id}/approvals/{approval_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** 提交审批决议 */
        post: operations["decide_approval_api_v1_threads__thread_id__approvals__approval_id__post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/artifacts": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** 产物列表（分页/筛选） */
        get: operations["list_artifacts_api_v1_artifacts_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/artifacts/trash": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** 回收站列表（已软删的产物，可恢复 / 彻底删除） */
        get: operations["list_trash_api_v1_artifacts_trash_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/artifacts/{artifact_id}/restore": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** 从回收站恢复（文件挪回原目录） */
        post: operations["restore_artifact_api_v1_artifacts__artifact_id__restore_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/artifacts/{artifact_id}/purge": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        /** 彻底删除（清掉回收站文件与记录，不可恢复） */
        delete: operations["purge_artifact_api_v1_artifacts__artifact_id__purge_delete"];
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/artifacts/{artifact_id}/open-apps": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** 当前产物可用于打开的本机程序 */
        get: operations["artifact_open_apps_api_v1_artifacts__artifact_id__open_apps_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/artifacts/{artifact_id}/open": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** 用系统程序打开（默认程序 / 已检测程序 / 打开方式选择器） */
        post: operations["open_artifact_api_v1_artifacts__artifact_id__open_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/artifacts/batch-delete": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** 批量软删产物（部分成功语义，逐条返回结果） */
        post: operations["batch_delete_artifacts_api_v1_artifacts_batch_delete_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/artifacts/{artifact_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** 产物元数据 */
        get: operations["get_artifact_api_v1_artifacts__artifact_id__get"];
        put?: never;
        post?: never;
        /** 软删产物（文件移入 data/trash，下载/预览返回 404） */
        delete: operations["delete_artifact_api_v1_artifacts__artifact_id__delete"];
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/artifacts/{artifact_id}/download": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** 产物下载（软删后 404）；inline=1 时浏览器内联打开（PDF 预览用） */
        get: operations["download_artifact_api_v1_artifacts__artifact_id__download_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/artifacts/{artifact_id}/thumbnail": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * 视频封面（抽第 1 帧，磁盘缓存）
         * @description 右栏媒体格用它当封面。
         *
         *     抽帧是同步阻塞（起 ffmpeg 进程），放线程池：一个 4K 视频解码一帧要几百毫秒，
         *     在事件循环里做会把 SSE 心跳一起卡住。
         */
        get: operations["artifact_thumbnail_api_v1_artifacts__artifact_id__thumbnail_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/artifacts/{artifact_id}/preview": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** 产物预览（HTML 片段） */
        get: operations["preview_artifact_api_v1_artifacts__artifact_id__preview_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/artifacts/{artifact_id}/regenerate": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** 基于原 run 的任务消息重新生成（SSE 返回新 run） */
        post: operations["regenerate_artifact_api_v1_artifacts__artifact_id__regenerate_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/settings": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** 读取设置（含来源 db/env/default 与密钥引用） */
        get: operations["get_settings_api_v1_settings_get"];
        /** 更新设置（保存即热生效） */
        put: operations["update_settings_api_v1_settings_put"];
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/models": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** 模型供应商列表（不含明文 Key，只返回引用与探测状态） */
        get: operations["list_models_api_v1_models_get"];
        put?: never;
        /** 新增/更新模型登记（api_key_ref 只允许 env:NAME） */
        post: operations["upsert_model_api_v1_models_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/models/{model_id}/key": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        /** 保存供应商 Key（明文只落本地 .env，响应仅回显掩码） */
        put: operations["save_model_key_api_v1_models__model_id__key_put"];
        post?: never;
        /** 断开供应商 Key（进程 env、Settings、本地 .env 三处同清，分享/部署前用） */
        delete: operations["disconnect_model_key_api_v1_models__model_id__key_delete"];
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/models/{model_id}/balance": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** 查供应商账户余额（对账用：确认本地账单花的是这个账号） */
        get: operations["model_balance_api_v1_models__model_id__balance_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/models/{model_id}/test": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** 真实探测模型（失败返回脱敏原因，不泄露 Key） */
        post: operations["test_model_api_v1_models__model_id__test_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/templates": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** 模板列表（内置 + 自定义） */
        get: operations["list_templates_api_v1_templates_get"];
        put?: never;
        /** 新增自定义模板（存 settings 表） */
        post: operations["create_template_api_v1_templates_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/templates/{template_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        /** 删除自定义模板（内置模板不可删） */
        delete: operations["delete_template_api_v1_templates__template_id__delete"];
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/templates/{template_id}/render": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** 用模板生成 DOCX 产物（同步返回产物元数据） */
        post: operations["render_template_api_v1_templates__template_id__render_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/skills": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** 已加载技能与启用状态 */
        get: operations["list_skills_api_v1_skills_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/skills/catalog": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** 技能库：可一键添加的内置技能（未添加的不进提示词） */
        get: operations["list_skill_catalog_api_v1_skills_catalog_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/skills/catalog/{skill_id}/install": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** 从技能库添加技能（复制到 app/skills 并默认启用） */
        post: operations["install_skill_from_catalog_api_v1_skills_catalog__skill_id__install_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/skills/catalog/{slug}/detail": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** 技能库条目详情（元信息 + 正文） */
        get: operations["skill_catalog_detail_api_v1_skills_catalog__slug__detail_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/skills/{skill_id}/detail": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** 已安装技能详情（元信息 + 正文） */
        get: operations["skill_detail_api_v1_skills__skill_id__detail_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/skills/audit": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** 逐个技能过准入闸门：结构 / 调用条件 / 能力边界 / 验收标准 / 质量分 */
        get: operations["audit_skills_api_v1_skills_audit_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/skills/{skill_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        /** 删除技能（目录挪进 app/skills/.trash，可人工捞回） */
        delete: operations["delete_skill_api_v1_skills__skill_id__delete"];
        options?: never;
        head?: never;
        /** 启用/停用技能（立即影响运行时提示词与模板 enabled 状态） */
        patch: operations["patch_skill_api_v1_skills__skill_id__patch"];
        trace?: never;
    };
    "/api/v1/skills/draft": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * 让当前模型把一句话需求写成一张技能便签（没模型时返回本地骨架）
         * @description 「先让模型写一版，再让人改」比「从空白模板开始」容易得多。
         *
         *     产物是一份合法的 SKILL.md，前端拿走后仍然走 /skills/import 落盘，
         *     所以这里不写任何文件，也不改任何运行期状态。
         */
        post: operations["draft_skill_api_v1_skills_draft_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/skills/import": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** 导入技能（上传一个 SKILL.md，导入后立即出现在技能列表里） */
        post: operations["import_skill_api_v1_skills_import_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/skills/trash": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** 技能回收站：被删除、仍可恢复的技能目录 */
        get: operations["list_skill_trash_api_v1_skills_trash_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/skills/trash/{entry_id}/restore": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** 从技能回收站恢复（目标同名时拒绝覆盖） */
        post: operations["restore_skill_trash_api_v1_skills_trash__entry_id__restore_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/skills/trash/{entry_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        /** 彻底删除技能回收站条目（不可恢复） */
        delete: operations["purge_skill_trash_api_v1_skills_trash__entry_id__delete"];
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/skills/github": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * 从 GitHub 仓库导入开源技能（先过准入审查再落盘）
         * @description 把 GitHub 上的开源 Agent Skill 拉进来。
         *
         *     技能正文会进运行时提示词，等于让外部作者的话对 agent 发号施令，
         *     所以**先审查后入库**：审查结论里带出具体意见（危险指令、越权话术、
         *     保留名、正文体量），由人决定要不要留。
         */
        post: operations["import_skill_from_github_api_v1_skills_github_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/prompt-packs": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** 内置提示词包（按需求自动匹配注入本轮 system prompt） */
        get: operations["list_prompt_packs_api_v1_prompt_packs_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/sites/icon": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Site Icon
         * @description 返回某站点的图标字节；抓不到就 404，前端据此回退字母徽标。
         *
         *     刻意不做重定向、不暴露原始抓取地址：请求只在本机接口上发生，
         *     不会把用户的 IP 交给每一条检索结果的站点。
         */
        get: operations["site_icon_api_v1_sites_icon_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/knowledge/search": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** 检索知识库语料片段 */
        get: operations["search_api_v1_knowledge_search_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/knowledge/stats": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** 知识库语料规模 */
        get: operations["stats_api_v1_knowledge_stats_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/knowledge/cnki-profile": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * 知网学位论文风格画像
         * @description 论文格式/翻译/修改共用的规则画像；只读，更新走 backend/scripts/update_cnki_corpus.py。
         */
        get: operations["cnki_profile_api_v1_knowledge_cnki_profile_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/knowledge/collections": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** 知识域清单 */
        get: operations["collections_api_v1_knowledge_collections_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/knowledge/documents": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** 知识库文档清单 */
        get: operations["documents_api_v1_knowledge_documents_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/knowledge/outline": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** 知识库目录 */
        get: operations["outline_api_v1_knowledge_outline_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/knowledge/open/{chunk_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** 按片段定位打开原文 */
        get: operations["open_chunk_api_v1_knowledge_open__chunk_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/knowledge/find": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** 知识库字面精确查找 */
        get: operations["find_api_v1_knowledge_find_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/knowledge/retrieve": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** 检索并生成知识简报 */
        post: operations["retrieve_api_v1_knowledge_retrieve_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/knowledge/cite/verify": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** 核对引用 */
        post: operations["cite_verify_api_v1_knowledge_cite_verify_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/knowledge/review": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * 知识包准入审查
         * @description 给准备入库的知识包做准入审查。
         *
         *     门禁跟「发送门禁」同一思路：判定发生在入库之前，不通过就不许进。
         *     这里只做判定、不写盘——写盘走 ``scripts/ingest_knowledge_packs.py``，
         *     那一侧同样会调这套规则，两边不会出现「接口说合格、脚本说不合格」。
         *
         *     只判定不写盘，所以前端可以随时拿现有知识包问一遍「这份还合不合格」，
         *     页面上的准入标记才是真的过了审，而不是前端自己写死的。
         */
        post: operations["review_api_v1_knowledge_review_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/projects": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** 项目列表（含文件数 / 最近修改 / 目录是否还在） */
        get: operations["list_projects_api_v1_projects_get"];
        put?: never;
        /** 把本地文件夹添加为项目 */
        post: operations["create_project_api_v1_projects_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/projects/{project_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        /** 移除项目（只取消登记，不删文件） */
        delete: operations["delete_project_api_v1_projects__project_id__delete"];
        options?: never;
        head?: never;
        /** 重命名项目 / 置顶 */
        patch: operations["update_project_api_v1_projects__project_id__patch"];
        trace?: never;
    };
    "/api/v1/projects/{project_id}/files": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** 项目内的文档列表（docx/pdf/xlsx/md/txt/pptx，按修改时间倒序） */
        get: operations["list_project_files_api_v1_projects__project_id__files_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/projects/{project_id}/reveal": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** 在系统文件管理器中打开项目文件夹 */
        post: operations["reveal_project_api_v1_projects__project_id__reveal_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/storage/browse": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** 浏览本机文件夹（目录选择器用，只列子目录不列文件） */
        get: operations["browse_storage_api_v1_storage_browse_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/storage/browse/mkdir": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** 在指定目录下新建文件夹 */
        post: operations["make_storage_dir_api_v1_storage_browse_mkdir_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/storage/paths": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** 本机存储目录（绝对路径 / 是否存在 / 文件数） */
        get: operations["get_storage_paths_api_v1_storage_paths_get"];
        /** 修改存储目录（绝对路径；传空表示恢复默认） */
        put: operations["set_storage_paths_api_v1_storage_paths_put"];
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/storage/reveal": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** 在系统文件管理器中打开存储目录 */
        post: operations["reveal_storage_api_v1_storage_reveal_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/desktop/package": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** 桌面端安装包：可交付状态 + 上次保存的位置 */
        get: operations["get_desktop_package_api_v1_desktop_package_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/desktop/package/download": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** 把桌面端安装包保存到本机（默认系统下载目录） */
        post: operations["download_desktop_package_api_v1_desktop_package_download_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/desktop/package/reveal": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** 在文件管理器中定位已保存的安装包 */
        post: operations["reveal_desktop_package_api_v1_desktop_package_reveal_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/desktop/package/open": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** 打开已保存的安装包（重新安装 / 再次启动桌面端） */
        post: operations["open_desktop_package_api_v1_desktop_package_open_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/download/desktop/info": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** 桌面端安装包：能不能下、多大、什么版本 */
        get: operations["download_info_api_v1_download_desktop_info_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/download/desktop": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** 下载桌面端安装包（公开；只交付服务端认的那一个文件） */
        get: operations["download_desktop_api_v1_download_desktop_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/download/desktop/save": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** 把桌面端安装包直接保存到本机下载文件夹（公开；不经过浏览器下载） */
        post: operations["save_desktop_api_v1_download_desktop_save_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/tools": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** 已注册工具（含 JSON Schema 与启用状态） */
        get: operations["list_tools_api_v1_tools_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/tools/{tool_name}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        /** 启用 / 停用单个工具（插件开关按组调它） */
        patch: operations["patch_tool_api_v1_tools__tool_name__patch"];
        trace?: never;
    };
    "/api/v1/subagents": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** 已实现的子智能体目录 */
        get: operations["list_subagents_api_v1_subagents_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/threads/{thread_id}/audit": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** 会话审计 */
        get: operations["audit_thread_api_v1_threads__thread_id__audit_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/usage/summary": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** 用量汇总（按日/供应商/模型聚合，支持 7d/30d） */
        get: operations["usage_summary_api_v1_usage_summary_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/audit/export": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** 审计导出（json/csv，返回文件下载） */
        get: operations["export_audit_api_v1_audit_export_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/feedback": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** 提交意见反馈（本机存档 + 生成邮件） */
        post: operations["submit_feedback_api_v1_feedback_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/prompts/enhance": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * 增强提示词：把一句话需求补成可执行的指令（没模型时按本地规则补全）
         * @description 空文本在入口就拒掉：把空白喂给模型只会换回一句「请描述你的需求」。
         */
        post: operations["enhance_api_v1_prompts_enhance_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/account/me": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** 当前用户资料 */
        get: operations["get_account_api_v1_account_me_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/account/profile": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        /** 修改显示名 */
        patch: operations["rename_account_api_v1_account_profile_patch"];
        trace?: never;
    };
    "/api/v1/account/logout": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** 退出登录 */
        post: operations["logout_api_v1_account_logout_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/account/logout-all": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * 退出全部设备
         * @description 撤销当前账号的所有服务端会话（含当前会话）——怀疑账号泄露时一键踢掉全部设备。
         */
        post: operations["logout_all_api_v1_account_logout_all_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/update/check": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** 检查前端是否有新构建 */
        get: operations["check_update_api_v1_update_check_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/code/run": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** 运行对话里的一段 Python 代码 */
        post: operations["run_code_api_v1_code_run_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
}
export type webhooks = Record<string, never>;
export interface components {
    schemas: {
        /** AccountLogoutOut */
        AccountLogoutOut: {
            /** Trace Id */
            trace_id: string;
            /** Ok */
            ok: boolean;
            /**
             * Auth Mode
             * @description local：本机免登录（退出是空操作）；account：账号体系
             */
            auth_mode: string;
            /**
             * Signed In
             * @description 退出后的登录态；local 模式仍为 true
             */
            signed_in: boolean;
            /**
             * Next
             * @description 退出后应跳转的地址；没有登录页时为空串
             * @default
             */
            next: string;
            /**
             * Message
             * @description 给用户看的一句说明（前端直接 toast）
             */
            message: string;
        };
        /**
         * AccountProfileOut
         * @description 左栏底部身份卡的数据源：一次拿全，前端不再拼静态常量。
         */
        AccountProfileOut: {
            /** Trace Id */
            trace_id: string;
            /**
             * Display Name
             * @description 界面显示名（可改，存本机设置表）
             */
            display_name: string;
            /**
             * Initial
             * @description 头像首字（取显示名第一个字）
             */
            initial: string;
            /**
             * Workspace
             * @description 工作区名；本机部署固定为「本地工作区」
             */
            workspace: string;
            /**
             * Plan
             * @description 版本档位，如「本地体验版」
             */
            plan: string;
            /**
             * Version
             * @description 应用版本，带 V 前缀，与 /health 同源
             */
            version: string;
            /**
             * Auth Mode
             * @description local：本机免登录；account：账号体系（待接入）
             */
            auth_mode: string;
            /**
             * Signed In
             * @description 是否处于登录态；local 模式恒 true
             */
            signed_in: boolean;
            /**
             * Editable
             * @description 名称是否可改（将来只读账号会返回 false）
             */
            editable: boolean;
            /**
             * Name Max Chars
             * @description 名称长度上限
             */
            name_max_chars: number;
        };
        /** AccountRenameIn */
        AccountRenameIn: {
            /**
             * Display Name
             * @description 新名称：首尾空白会被去掉，换行与连续空格压成单个空格
             */
            display_name: string;
        };
        /** ApprovalDecisionOut */
        ApprovalDecisionOut: {
            /** Trace Id */
            trace_id: string;
            /** Approval Id */
            approval_id: string;
            /** Decision */
            decision: string;
            /** Decided At */
            decided_at: string;
            /** Resumed */
            resumed: boolean;
        };
        /** ApprovalOut */
        ApprovalOut: {
            /** Approval Id */
            approval_id: string;
            /** Thread Id */
            thread_id: string;
            /** Run Id */
            run_id: string | null;
            /** Tool */
            tool: string;
            /** Risk */
            risk: string;
            /** Payload */
            payload?: {
                [key: string]: unknown;
            };
            /** Decision */
            decision?: string | null;
            /** Comment */
            comment?: string | null;
            /** Created At */
            created_at: string;
            /** Decided At */
            decided_at?: string | null;
            /**
             * Policy Version
             * @default v1
             */
            policy_version: string;
            /** Extra */
            extra?: {
                [key: string]: unknown;
            };
        };
        /** ApprovalRequestIn */
        ApprovalRequestIn: {
            /**
             * Decision
             * @description approved | rejected
             */
            decision: string;
            /** Comment */
            comment?: string | null;
        };
        /** ArtifactBatchDeleteIn */
        ArtifactBatchDeleteIn: {
            /**
             * Artifact Ids
             * @description 待软删的产物 ID 列表（单次上限 200，重复 ID 自动去重）
             */
            artifact_ids?: string[];
        };
        /** ArtifactBatchDeleteItem */
        ArtifactBatchDeleteItem: {
            /** Artifact Id */
            artifact_id: string;
            /** Deleted */
            deleted: boolean;
            /**
             * Message
             * @description 失败原因（成功时为空）
             * @default
             */
            message: string;
        };
        /** ArtifactBatchDeleteOut */
        ArtifactBatchDeleteOut: {
            /** Trace Id */
            trace_id: string;
            /**
             * Requested
             * @description 去重后的请求数量
             */
            requested: number;
            /**
             * Deleted
             * @description 实际软删成功数量
             */
            deleted: number;
            /** Failed */
            failed?: components["schemas"]["ArtifactBatchDeleteItem"][];
            /**
             * Trashed
             * @description 移入回收站的文件路径
             */
            trashed?: string[];
        };
        /** ArtifactEnvelope */
        ArtifactEnvelope: {
            /** Artifact Id */
            artifact_id: string;
            /**
             * Type
             * @description docx | pdf | xlsx | pptx | txt | upload
             */
            type: string;
            /** Filename */
            filename: string;
            /** Size */
            size: number;
            /**
             * Sha256
             * @default
             */
            sha256: string;
            /**
             * Content Type
             * @default
             */
            content_type: string;
            /** Created At */
            created_at: string;
            /** Thread Id */
            thread_id: string;
            /** Run Id */
            run_id?: string | null;
            /** Download Url */
            download_url: string;
            /** Preview Url */
            preview_url: string;
            /** Extra */
            extra?: {
                [key: string]: unknown;
            };
            /**
             * Sources
             * @description 生成该产物的素材文件名；同一天多份产物靠它区分是哪一份
             */
            sources?: string[];
            /**
             * Has Preview File
             * @default false
             */
            has_preview_file: boolean;
            /**
             * Has Text
             * @default false
             */
            has_text: boolean;
            /** Trace Id */
            trace_id: string;
        };
        /** ArtifactListOut */
        ArtifactListOut: {
            /** Trace Id */
            trace_id: string;
            /** Artifacts */
            artifacts: components["schemas"]["ArtifactOut"][];
            /**
             * Total
             * @default 0
             */
            total: number;
            /**
             * Page
             * @default 1
             */
            page: number;
            /**
             * Page Size
             * @default 20
             */
            page_size: number;
        };
        /** ArtifactOut */
        ArtifactOut: {
            /** Artifact Id */
            artifact_id: string;
            /**
             * Type
             * @description docx | pdf | xlsx | pptx | txt | upload
             */
            type: string;
            /** Filename */
            filename: string;
            /** Size */
            size: number;
            /**
             * Sha256
             * @default
             */
            sha256: string;
            /**
             * Content Type
             * @default
             */
            content_type: string;
            /** Created At */
            created_at: string;
            /** Thread Id */
            thread_id: string;
            /** Run Id */
            run_id?: string | null;
            /** Download Url */
            download_url: string;
            /** Preview Url */
            preview_url: string;
            /** Extra */
            extra?: {
                [key: string]: unknown;
            };
            /**
             * Sources
             * @description 生成该产物的素材文件名；同一天多份产物靠它区分是哪一份
             */
            sources?: string[];
            /**
             * Has Preview File
             * @default false
             */
            has_preview_file: boolean;
            /**
             * Has Text
             * @default false
             */
            has_text: boolean;
        };
        /**
         * ArtifactTrashItem
         * @description 回收站条目：多一个删除时间与「文件是否可挪回」标记。
         */
        ArtifactTrashItem: {
            /** Artifact Id */
            artifact_id: string;
            /**
             * Type
             * @description docx | pdf | xlsx | pptx | txt | upload
             */
            type: string;
            /** Filename */
            filename: string;
            /** Size */
            size: number;
            /**
             * Sha256
             * @default
             */
            sha256: string;
            /**
             * Content Type
             * @default
             */
            content_type: string;
            /** Created At */
            created_at: string;
            /** Thread Id */
            thread_id: string;
            /** Run Id */
            run_id?: string | null;
            /** Download Url */
            download_url: string;
            /** Preview Url */
            preview_url: string;
            /** Extra */
            extra?: {
                [key: string]: unknown;
            };
            /**
             * Sources
             * @description 生成该产物的素材文件名；同一天多份产物靠它区分是哪一份
             */
            sources?: string[];
            /**
             * Has Preview File
             * @default false
             */
            has_preview_file: boolean;
            /**
             * Has Text
             * @default false
             */
            has_text: boolean;
            /**
             * Deleted At
             * @description 软删时间
             */
            deleted_at?: string | null;
            /**
             * Restorable
             * @description 文件仍在回收站目录，可恢复
             * @default true
             */
            restorable: boolean;
        };
        /** ArtifactTrashListOut */
        ArtifactTrashListOut: {
            /** Trace Id */
            trace_id: string;
            /** Artifacts */
            artifacts: components["schemas"]["ArtifactTrashItem"][];
            /** Total */
            total: number;
            /** Page */
            page: number;
            /** Page Size */
            page_size: number;
        };
        /** AuditOut */
        AuditOut: {
            /** Trace Id */
            trace_id: string;
            /** Thread Id */
            thread_id: string;
            /**
             * Thread Title
             * @default
             */
            thread_title: string;
            /** Runs */
            runs: components["schemas"]["AuditRunOut"][];
            /** Approvals */
            approvals: components["schemas"]["ApprovalOut"][];
            /** Artifacts */
            artifacts: components["schemas"]["ArtifactOut"][];
        };
        /** AuditRunOut */
        AuditRunOut: {
            /** Run Id */
            run_id: string;
            /** Started At */
            started_at: string;
            /** Finished At */
            finished_at?: string | null;
            /** Status */
            status: string;
            /** Mode */
            mode: string;
            /** Engine */
            engine: string;
            /** Provider */
            provider: string;
            /** Model */
            model: string;
            /** Tokens */
            tokens: number;
            /** Cost Cny */
            cost_cny: number;
            /** Elapsed Ms */
            elapsed_ms: number;
            /** Error Code */
            error_code?: string | null;
            /**
             * Degraded
             * @default false
             */
            degraded: boolean;
            /**
             * Request Ids
             * @description 最近几次模型调用的供应商请求 id（用于与供应商控制台对账）
             */
            request_ids?: string[];
            /**
             * Calls
             * @description 本轮外部模型调用次数
             * @default 0
             */
            calls: number;
            /**
             * Verified Calls
             * @description 带回执 id 的调用次数；小于 calls 说明有调用没拿到回执
             * @default 0
             */
            verified_calls: number;
            /**
             * Provider Model
             * @description 供应商回执里的实际模型名，可能与配置的 model 不同（官方侧会做重路由）
             */
            provider_model?: string | null;
            /** Approvals */
            approvals?: {
                [key: string]: unknown;
            }[];
            /** Artifacts */
            artifacts?: {
                [key: string]: unknown;
            }[];
        };
        /** AuthLoginIn */
        AuthLoginIn: {
            /** Username */
            username: string;
            /** Password */
            password: string;
        };
        /** AuthLoginOut */
        AuthLoginOut: {
            /** Trace Id */
            trace_id: string;
            /** Ok */
            ok: boolean;
            /** Username */
            username: string;
            /** Display Name */
            display_name: string;
        };
        /**
         * AuthResetIn
         * @description 忘记密码时直接重置：填新账号与新密码，不要求旧凭据。
         */
        AuthResetIn: {
            /** Username */
            username: string;
            /** Password */
            password: string;
            /**
             * Display Name
             * @default
             */
            display_name: string;
        };
        /** AuthResetOut */
        AuthResetOut: {
            /** Trace Id */
            trace_id: string;
            /** Ok */
            ok: boolean;
            /** Username */
            username: string;
        };
        /** AuthSetupIn */
        AuthSetupIn: {
            /** Username */
            username: string;
            /** Password */
            password: string;
            /**
             * Display Name
             * @default
             */
            display_name: string;
        };
        /** AuthStatusOut */
        AuthStatusOut: {
            /** Trace Id */
            trace_id: string;
            /** Authenticated */
            authenticated: boolean;
            /** Auth Required */
            auth_required: boolean;
            /**
             * Username
             * @default
             */
            username: string;
            /**
             * Display Name
             * @default
             */
            display_name: string;
            /**
             * Bootstrap Available
             * @default false
             */
            bootstrap_available: boolean;
            /**
             * Next
             * @default
             */
            next: string;
        };
        /** Body_dictation_api_v1_dictation_post */
        Body_dictation_api_v1_dictation_post: {
            /**
             * File
             * @description webm/opus、wav、mp3 均可，建议 16kHz 单声道
             */
            file: string;
        };
        /** Body_import_skill_api_v1_skills_import_post */
        Body_import_skill_api_v1_skills_import_post: {
            /** File */
            file: string;
        };
        /** Body_upload_files_api_v1_threads__thread_id__files_post */
        Body_upload_files_api_v1_threads__thread_id__files_post: {
            /** File */
            file?: string | null;
            /** Files */
            files?: string[] | null;
        };
        /** CatalogSkillOut */
        CatalogSkillOut: {
            /** Name */
            name: string;
            /**
             * Title
             * @description 展示名（frontmatter 的 title，缺省回落 name）
             * @default
             */
            title: string;
            /** Description */
            description: string;
            /** Triggers */
            triggers?: string[];
            /** Enabled */
            enabled: boolean;
            /**
             * Category
             * @description 技能分类，技能页的分类筛选用它
             * @default
             */
            category: string;
            /**
             * Icon
             * @description 图标键（doc/sheet/minutes/retro/shield/book），前端映射成图标
             * @default
             */
            icon: string;
            /**
             * Badge
             * @description 角标文案（必备精选 / 新功能推荐 / 开源），空串表示没有
             * @default
             */
            badge: string;
            /**
             * Source
             * @description 来源（开源仓库），外部技能才有
             * @default
             */
            source: string;
            /**
             * License
             * @description 许可证（Apache-2.0 等），外部技能才有
             * @default
             */
            license: string;
            /**
             * Stars
             * @description 上游仓库星标；0 表示没有统计
             * @default 0
             */
            stars: number;
            /**
             * Content Chars
             * @default 0
             */
            content_chars: number;
            /**
             * Slug
             * @description 技能目录名，安装时按它复制目录
             */
            slug: string;
            /**
             * Installed
             * @description 是否已添加到 app/skills（已添加的不再重复安装）
             */
            installed: boolean;
        };
        /** DeleteOut */
        DeleteOut: {
            /** Trace Id */
            trace_id: string;
            /**
             * Deleted
             * @default true
             */
            deleted: boolean;
            /** Artifact Id */
            artifact_id: string;
            /**
             * Trashed
             * @description 移入回收站的文件路径
             */
            trashed?: string[];
        };
        /** DesktopActionOut */
        DesktopActionOut: {
            /** Trace Id */
            trace_id: string;
            /** Ok */
            ok: boolean;
            /** Path */
            path?: string | null;
            /**
             * Exists
             * @description 动作前文件是否还在
             * @default false
             */
            exists: boolean;
            /** Error */
            error?: string | null;
        };
        /** DesktopDownloadIn */
        DesktopDownloadIn: {
            /**
             * Target Dir
             * @description 保存目录的绝对路径；空表示系统下载目录
             */
            target_dir?: string | null;
        };
        /** DesktopDownloadOut */
        DesktopDownloadOut: {
            /** Trace Id */
            trace_id: string;
            /** Ok */
            ok: boolean;
            /**
             * Path
             * @description 成功时的绝对路径
             */
            path?: string | null;
            saved?: components["schemas"]["DesktopSavedOut"] | null;
            /** Error */
            error?: string | null;
        };
        /** DesktopPackageOut */
        DesktopPackageOut: {
            /** Trace Id */
            trace_id: string;
            /**
             * Available
             * @description 服务端有没有可交付的安装包
             */
            available: boolean;
            /**
             * Filename
             * @description 交付时的文件名
             */
            filename: string;
            /**
             * Size
             * @description 安装包字节数；没有则为 0
             */
            size: number;
            /**
             * Platform
             * @description windows / macos / linux
             */
            platform: string;
            /**
             * Default Dir
             * @description 不指定目录时的默认保存位置（系统下载目录）
             */
            default_dir: string;
            /** @description 上次成功保存的记录 */
            saved?: components["schemas"]["DesktopSavedOut"] | null;
        };
        /**
         * DesktopSavedOut
         * @description 一次成功保存的记录（读取时现算文件是否还在）。
         */
        DesktopSavedOut: {
            /**
             * Path
             * @description 保存完成时的绝对路径
             */
            path: string;
            /**
             * Filename
             * @description 文件名
             */
            filename: string;
            /**
             * Size
             * @description 字节数
             */
            size: number;
            /**
             * Saved At
             * @description 保存时间（ISO 8601）
             */
            saved_at: string;
            /**
             * Exists
             * @description 此刻文件是否还在；被删 / 被移走为 false
             */
            exists: boolean;
            /**
             * Dir Exists
             * @description 所在目录是否还在
             */
            dir_exists: boolean;
            /**
             * Error
             * @description exists=false 时的原因说明
             */
            error?: string | null;
        };
        /**
         * DictationOut
         * @description 听写回执：直接给回填输入框的纯文本，meta 只用于提示「用了哪一档、多久」。
         */
        DictationOut: {
            /** Trace Id */
            trace_id: string;
            /**
             * Text
             * @description 转写后的纯文本（中文按字连接，不带时间戳）
             */
            text: string;
            /**
             * Meta
             * @description 模型/设备/耗时等，给界面写提示用
             */
            meta?: {
                [key: string]: unknown;
            };
        };
        /**
         * DownloadInfoOut
         * @description 展示页在按钮上要显示的信息；`available=false` 时按钮置灰并说明原因。
         */
        DownloadInfoOut: {
            /** Trace Id */
            trace_id: string;
            /**
             * Available
             * @description 服务端有没有可直接下载的安装包
             */
            available: boolean;
            /**
             * Platform
             * @description windows / macos / linux
             */
            platform: string;
            /**
             * Filename
             * @description 下载时的文件名
             */
            filename: string;
            /**
             * Size
             * @description 字节数；没有包时为 0
             */
            size: number;
            /**
             * Version
             * @description 后端版本，按钮上跟包一起显示
             */
            version: string;
            /**
             * Sha256
             * @description 包内容的 sha256，可用于校验；算不出来为 null
             */
            sha256?: string | null;
            /**
             * Url
             * @description 下载地址（相对路径，前端可直接挂到链接上）
             */
            url: string;
            /**
             * Reason
             * @description available=false 的原因，给人看的一句话
             */
            reason?: string | null;
        };
        /** ErrorDetail */
        ErrorDetail: {
            /**
             * Code
             * @description 错误码，见 core/errors.py ErrorCode 枚举
             */
            code: string;
            /**
             * Message
             * @description 人类可读错误信息
             */
            message: string;
            /**
             * Details
             * @description 结构化补充信息（可选）
             */
            details?: unknown | null;
        };
        /** ErrorResponse */
        ErrorResponse: {
            /**
             * Trace Id
             * @description 请求追踪 ID
             */
            trace_id: string;
            error: components["schemas"]["ErrorDetail"];
        };
        /** FeedbackIn */
        FeedbackIn: {
            /**
             * Kind
             * @description 反馈类型：bug | idea | other
             * @default idea
             */
            kind: string;
            /**
             * Message
             * @description 反馈内容（上限 1500 字，超出的部分会被截断）
             */
            message: string;
            /**
             * Contact
             * @description 可选：邮箱或微信，便于回访
             * @default
             */
            contact: string;
            /**
             * Include Diagnostics
             * @description 是否附带版本/引擎/窗口形态等环境信息（便于定位问题）
             * @default true
             */
            include_diagnostics: boolean;
            /**
             * Client
             * @description 前端上报的窗口形态/系统/屏幕等展示信息，只用于邮件正文
             */
            client?: {
                [key: string]: string;
            };
        };
        /** FeedbackOut */
        FeedbackOut: {
            /** Trace Id */
            trace_id: string;
            /**
             * Id
             * @description 反馈编号（本机存档的文件里也有）
             */
            id: string;
            /** Kind */
            kind: string;
            /**
             * Saved
             * @description 是否已写入本机存档
             */
            saved: boolean;
            /**
             * Saved Path
             * @description 本机存档文件路径
             */
            saved_path: string;
            /**
             * Target
             * @description 开发者收件邮箱；空串表示还没配置
             */
            target: string;
            /**
             * Subject
             * @description 邮件标题
             */
            subject: string;
            /**
             * Body
             * @description 邮件正文（可直接复制粘贴）
             */
            body: string;
            /**
             * Mailto
             * @description mailto 链接；target 为空时也是空串
             */
            mailto: string;
            /**
             * Truncated
             * @description 正文是否因过长被截断
             * @default false
             */
            truncated: boolean;
        };
        /** FileListOut */
        FileListOut: {
            /** Trace Id */
            trace_id: string;
            /** Thread Id */
            thread_id: string;
            /** Files */
            files: components["schemas"]["FileOut"][];
        };
        /** FileOut */
        FileOut: {
            /** File Id */
            file_id: string;
            /** Artifact Id */
            artifact_id: string;
            /** Filename */
            filename: string;
            /** Size */
            size: number;
            /** Type */
            type: string;
            /** Ext */
            ext: string;
            /** Chars */
            chars: number;
            /** Parsed */
            parsed: boolean;
            /**
             * Status
             * @description processing / ready / failed
             * @default ready
             */
            status: string;
            /**
             * Note
             * @description 收下了但读不出文字时的说明
             */
            note?: string | null;
            media?: components["schemas"]["MediaStatusOut"] | null;
            /**
             * Text Preview
             * @default
             */
            text_preview: string;
            /** Created At */
            created_at: string;
        };
        /**
         * FileRecognizeOut
         * @description 重试识别的回执：立刻返回 processing，结果由文件列表轮询拿到。
         */
        FileRecognizeOut: {
            /** Trace Id */
            trace_id: string;
            /** Artifact Id */
            artifact_id: string;
            /** Status */
            status: string;
            media?: components["schemas"]["MediaStatusOut"] | null;
        };
        /** HTTPValidationError */
        HTTPValidationError: {
            /** Detail */
            detail?: components["schemas"]["ValidationError"][];
        };
        /** HealthOut */
        HealthOut: {
            /** Trace Id */
            trace_id: string;
            /**
             * Status
             * @description 服务状态，固定 ok
             */
            status: string;
            /**
             * Version
             * @description 后端版本
             */
            version: string;
            /**
             * Git Sha
             * @description 当前提交 SHA（进程启动时载入的版本）
             */
            git_sha: string;
            /**
             * Git Sha Live
             * @description 仓库当前 HEAD；与 git_sha 不同说明后端进程比代码旧，需要重启
             * @default
             */
            git_sha_live: string;
            /**
             * Src Fp Frontend
             * @description 前端源码内容指纹（进程启动时的快照）；拿不到为空串
             * @default
             */
            src_fp_frontend: string;
            /**
             * Src Fp Backend
             * @description 后端源码内容指纹（进程启动时的快照）；拿不到为空串
             * @default
             */
            src_fp_backend: string;
            /**
             * Src Fp Frontend Live
             * @description 前端源码内容指纹（现读）；与前端构建时带进产物的指纹不同 = 界面该重建
             * @default
             */
            src_fp_frontend_live: string;
            /**
             * Src Fp Backend Live
             * @description 后端源码内容指纹（现读）；与启动快照不同 = 后端进程该重启
             * @default
             */
            src_fp_backend_live: string;
            /**
             * Dist Newer Than Src
             * @description frontend/dist 是否不比任何前端源码旧；指纹对不上但它为 true 时不提示（避免误报）
             * @default false
             */
            dist_newer_than_src: boolean;
            /**
             * Dist Built At
             * @description frontend/dist/index.html 的修改时间（epoch 秒）；没有产物时为 null
             */
            dist_built_at?: number | null;
            /**
             * Src Last Modified At
             * @description 前端源码里最新一个文件的修改时间（epoch 秒）；用于把「构建几点、源码几点改的」摆给用户看
             */
            src_last_modified_at?: number | null;
            /**
             * Mode
             * @description mock | real
             */
            mode: string;
            /**
             * Provider
             * @description 当前模型供应商
             */
            provider: string;
            /**
             * Model
             * @description 当前模型名
             */
            model: string;
            /**
             * Degraded
             * @description 真实模型探测失败后是否已降级
             */
            degraded: boolean;
            /**
             * Degraded Reason
             * @description 降级原因（人话，便于判断是 Key、网络还是模型名的问题）
             * @default
             */
            degraded_reason: string;
            /** Mock */
            mock: boolean;
            /**
             * Tools
             * @description 已注册工具数量
             */
            tools: number;
            /**
             * Subagents
             * @description 子智能体数量
             */
            subagents: number;
            /**
             * Skills
             * @description 已加载技能名
             */
            skills: string[];
            /** Prompt Version */
            prompt_version: string;
            /**
             * Engine
             * @description 配置的引擎：mock | real | deepagents
             * @default real
             */
            engine: string;
            /**
             * Engine Effective
             * @description 实际生效引擎（无 Key/引擎未实现时自动降级）
             * @default mock
             */
            engine_effective: string;
            /**
             * Engine Supported
             * @description 配置的引擎是否已有实现（deepagents 为 planned）
             * @default true
             */
            engine_supported: boolean;
            /**
             * Engine Reason
             * @description 实际生效引擎与配置不一致时的人话原因（开关/缺 Key/探测失败）
             * @default
             */
            engine_reason: string;
            /**
             * Model Ready
             * @description 真实引擎下是否有可用模型（演示模式恒为 true）；false 时界面应拦住发送
             * @default true
             */
            model_ready: boolean;
            /**
             * Model Hint
             * @description model_ready=false 时的引导文案（怎么把模型配上）
             * @default
             */
            model_hint: string;
            /** Engines */
            engines?: string[];
            /** Approval Tools */
            approval_tools?: string[];
            /**
             * Media
             * @description 媒体识别能力：ocr / asr 是否可用、转写模型名、单次上限（分钟）
             */
            media?: {
                [key: string]: unknown;
            };
        };
        /** KnowledgeCitationOut */
        KnowledgeCitationOut: {
            /**
             * Ref Id
             * @default
             */
            ref_id: string;
            /**
             * Chunk Id
             * @default
             */
            chunk_id: string;
            /**
             * Doc Id
             * @default
             */
            doc_id: string;
            /**
             * Source
             * @default
             */
            source: string;
            /**
             * Section
             * @default
             */
            section: string;
            /**
             * Title
             * @default
             */
            title: string;
            /**
             * Citation
             * @default
             */
            citation: string;
            /**
             * Score
             * @default 0
             */
            score: number;
            /**
             * Query
             * @default
             */
            query: string;
            /**
             * Quote
             * @default
             */
            quote: string;
            /**
             * Verified
             * @default true
             */
            verified: boolean;
        };
        /** KnowledgeCiteDetailOut */
        KnowledgeCiteDetailOut: {
            /**
             * Ref Id
             * @default
             */
            ref_id: string;
            /**
             * Chunk Id
             * @default
             */
            chunk_id: string;
            /**
             * Found
             * @default false
             */
            found: boolean;
            /**
             * Quote Found
             * @default false
             */
            quote_found: boolean;
            /**
             * Valid
             * @default false
             */
            valid: boolean;
            /**
             * Source
             * @default
             */
            source: string;
            /**
             * Section
             * @default
             */
            section: string;
        };
        /** KnowledgeCiteVerifyIn */
        KnowledgeCiteVerifyIn: {
            /** Citations */
            citations?: components["schemas"]["KnowledgeCitationOut"][];
        };
        /** KnowledgeCiteVerifyOut */
        KnowledgeCiteVerifyOut: {
            /**
             * Total
             * @default 0
             */
            total: number;
            /**
             * Valid
             * @default 0
             */
            valid: number;
            /**
             * Invalid
             * @default 0
             */
            invalid: number;
            /**
             * Coverage
             * @default 0
             */
            coverage: number;
            /** Details */
            details?: components["schemas"]["KnowledgeCiteDetailOut"][];
        };
        /** KnowledgeCollectionOut */
        KnowledgeCollectionOut: {
            /** Name */
            name: string;
            /**
             * Documents
             * @default 0
             */
            documents: number;
            /**
             * Chunks
             * @default 0
             */
            chunks: number;
        };
        /** KnowledgeDocumentOut */
        KnowledgeDocumentOut: {
            /** Doc Id */
            doc_id: string;
            /** Source */
            source: string;
            /** Title */
            title: string;
            /**
             * Readable Title
             * @default
             */
            readable_title: string;
            /**
             * Summary
             * @default
             */
            summary: string;
            /** Kind */
            kind: string;
            /**
             * Kind Label
             * @default
             */
            kind_label: string;
            /** Tags */
            tags?: string[];
            /**
             * Collection
             * @default project
             */
            collection: string;
            /**
             * Doc Type
             * @default
             */
            doc_type: string;
            /**
             * Lang
             * @default
             */
            lang: string;
            /**
             * Template
             * @default
             */
            template: string;
            /**
             * Updated At
             * @default
             */
            updated_at: string;
            /**
             * Version
             * @default
             */
            version: string;
            /**
             * Chunks
             * @default 0
             */
            chunks: number;
            /**
             * Chars
             * @default 0
             */
            chars: number;
        };
        /** KnowledgeFindMatchOut */
        KnowledgeFindMatchOut: {
            /** Id */
            id: string;
            /**
             * Doc Id
             * @default
             */
            doc_id: string;
            /** Title */
            title: string;
            /** Source */
            source: string;
            /**
             * Section
             * @default
             */
            section: string;
            /** Snippet */
            snippet: string;
            /** Kind */
            kind: string;
            /** Tags */
            tags?: string[];
            /**
             * Collection
             * @default project
             */
            collection: string;
            /**
             * Doc Type
             * @default
             */
            doc_type: string;
            /**
             * Lang
             * @default
             */
            lang: string;
            /**
             * Template
             * @default
             */
            template: string;
            /** Metadata */
            metadata?: {
                [key: string]: unknown;
            };
            /** Score */
            score: number;
            /**
             * Updatedat
             * @default
             */
            updatedAt: string;
            /**
             * Version
             * @default
             */
            version: string;
            locator?: components["schemas"]["KnowledgeLocatorOut"] | null;
            /**
             * Citation
             * @default
             */
            citation: string;
            /**
             * Match
             * @default
             */
            match: string;
            /**
             * Context
             * @default
             */
            context: string;
        };
        /** KnowledgeFindOut */
        KnowledgeFindOut: {
            /** Pattern */
            pattern: string;
            /** Matches */
            matches?: components["schemas"]["KnowledgeFindMatchOut"][];
            /**
             * Total
             * @default 0
             */
            total: number;
        };
        /** KnowledgeHitOut */
        KnowledgeHitOut: {
            /** Id */
            id: string;
            /**
             * Doc Id
             * @default
             */
            doc_id: string;
            /** Title */
            title: string;
            /** Source */
            source: string;
            /**
             * Section
             * @default
             */
            section: string;
            /** Snippet */
            snippet: string;
            /** Kind */
            kind: string;
            /** Tags */
            tags?: string[];
            /**
             * Collection
             * @default project
             */
            collection: string;
            /**
             * Doc Type
             * @default
             */
            doc_type: string;
            /**
             * Lang
             * @default
             */
            lang: string;
            /**
             * Template
             * @default
             */
            template: string;
            /** Metadata */
            metadata?: {
                [key: string]: unknown;
            };
            /** Score */
            score: number;
            /**
             * Updatedat
             * @default
             */
            updatedAt: string;
            /**
             * Version
             * @default
             */
            version: string;
            locator?: components["schemas"]["KnowledgeLocatorOut"] | null;
            /**
             * Citation
             * @default
             */
            citation: string;
        };
        /** KnowledgeLocatorOut */
        KnowledgeLocatorOut: {
            /**
             * File
             * @default
             */
            file: string;
            /**
             * Section
             * @default
             */
            section: string;
            /**
             * Block
             * @default 0
             */
            block: number;
            /**
             * Start
             * @default 0
             */
            start: number;
        };
        /** KnowledgeOpenOut */
        KnowledgeOpenOut: {
            hit: components["schemas"]["KnowledgeHitOut"];
            /** Text */
            text: string;
            /**
             * Truncated
             * @default false
             */
            truncated: boolean;
            /**
             * Chars
             * @default 0
             */
            chars: number;
        };
        /** KnowledgeOutlineDocumentOut */
        KnowledgeOutlineDocumentOut: {
            /** Doc Id */
            doc_id: string;
            /** Source */
            source: string;
            /** Title */
            title: string;
            /** Kind */
            kind: string;
            /**
             * Collection
             * @default project
             */
            collection: string;
            /**
             * Doc Type
             * @default
             */
            doc_type: string;
            /**
             * Lang
             * @default
             */
            lang: string;
            /**
             * Template
             * @default
             */
            template: string;
            /**
             * Version
             * @default
             */
            version: string;
            /**
             * Updated At
             * @default
             */
            updated_at: string;
            /**
             * Chunks
             * @default 0
             */
            chunks: number;
            /** Sections */
            sections?: components["schemas"]["KnowledgeOutlineSectionOut"][];
        };
        /** KnowledgeOutlineOut */
        KnowledgeOutlineOut: {
            /** Documents */
            documents?: components["schemas"]["KnowledgeOutlineDocumentOut"][];
            /**
             * Total Documents
             * @default 0
             */
            total_documents: number;
            /**
             * Total Chunks
             * @default 0
             */
            total_chunks: number;
        };
        /** KnowledgeOutlineSectionOut */
        KnowledgeOutlineSectionOut: {
            /** Section */
            section: string;
            /** Chunks */
            chunks?: string[];
            /**
             * Chars
             * @default 0
             */
            chars: number;
        };
        /** KnowledgeRetrieveIn */
        KnowledgeRetrieveIn: {
            /** Query */
            query: string;
            /**
             * Top K
             * @default 5
             */
            top_k: number;
            /**
             * Collection
             * @default
             */
            collection: string;
            /**
             * Doc Type
             * @default
             */
            doc_type: string;
            /**
             * Lang
             * @default
             */
            lang: string;
            /**
             * Template
             * @default
             */
            template: string;
            /**
             * Purpose
             * @default
             */
            purpose: string;
        };
        /** KnowledgeRetrieveOut */
        KnowledgeRetrieveOut: {
            /** Hits */
            hits?: components["schemas"]["KnowledgeHitOut"][];
            /** Citations */
            citations?: components["schemas"]["KnowledgeCitationOut"][];
            /**
             * Passages
             * @default
             */
            passages: string;
            /**
             * Level
             * @default none
             */
            level: string;
            /** Queries */
            queries?: string[];
            /**
             * Took Ms
             * @default 0
             */
            took_ms: number;
            /**
             * Total Blocks
             * @default 0
             */
            total_blocks: number;
            /**
             * Reason
             * @default
             */
            reason: string;
        };
        /**
         * KnowledgeReviewBatchIn
         * @description 一次审一批。
         *
         *     页面上每张卡片都要显示自己的准入结论，如果一个包发一次请求，
         *     打开一次知识库就是几十个来回；一次审完整库才不至于卡住列表。
         */
        KnowledgeReviewBatchIn: {
            /** Packs */
            packs?: components["schemas"]["KnowledgeReviewIn"][];
        };
        /**
         * KnowledgeReviewIn
         * @description 待审的知识包，形状与前端 KnowledgePack 一致。
         */
        KnowledgeReviewIn: {
            /**
             * Id
             * @default
             */
            id: string;
            /**
             * Title
             * @default
             */
            title: string;
            /**
             * Category
             * @default
             */
            category: string;
            /**
             * Summary
             * @default
             */
            summary: string;
            /**
             * Audience
             * @default
             */
            audience: string;
            /**
             * Updatedat
             * @default
             */
            updatedAt: string;
            /**
             * Readminutes
             * @default 0
             */
            readMinutes: number;
            /** Tags */
            tags?: string[];
            /** Sections */
            sections?: {
                [key: string]: unknown;
            }[];
            /** Sources */
            sources?: {
                [key: string]: unknown;
            }[];
            /** Resources */
            resources?: {
                [key: string]: unknown;
            }[];
        };
        /** KnowledgeReviewIssueOut */
        KnowledgeReviewIssueOut: {
            /** Code */
            code: string;
            /** Message */
            message: string;
            /**
             * Severity
             * @default fail
             */
            severity: string;
        };
        /** KnowledgeReviewItemOut */
        KnowledgeReviewItemOut: {
            /** Subject */
            subject: string;
            /**
             * Pack Id
             * @default
             */
            pack_id: string;
            /** Verdict */
            verdict: string;
            /** Passed */
            passed: boolean;
            /** Issues */
            issues?: components["schemas"]["KnowledgeReviewIssueOut"][];
        };
        /** KnowledgeReviewOut */
        KnowledgeReviewOut: {
            /**
             * Total
             * @default 0
             */
            total: number;
            /**
             * Passed
             * @default 0
             */
            passed: number;
            /**
             * Warned
             * @default 0
             */
            warned: number;
            /**
             * Failed
             * @default 0
             */
            failed: number;
            /** Items */
            items?: components["schemas"]["KnowledgeReviewItemOut"][];
        };
        /** KnowledgeSearchOut */
        KnowledgeSearchOut: {
            /** Hits */
            hits?: components["schemas"]["KnowledgeHitOut"][];
            /**
             * Total
             * @description 库内片段总量，不等于本次返回条数
             */
            total: number;
            /**
             * Matched
             * @description 本次返回范围内的命中片段数，不等于全库命中总数
             * @default 0
             */
            matched: number;
            /**
             * Level
             * @description browsing | strong | weak | none
             */
            level: string;
            /**
             * Tookms
             * @default 0
             */
            tookMs: number;
            /**
             * Passages
             * @description 给 Agent 注入的带编号片段文本
             * @default
             */
            passages: string;
        };
        /** KnowledgeStatsOut */
        KnowledgeStatsOut: {
            /** Blocks */
            blocks: number;
            /** Documents */
            documents: number;
            /** Kinds */
            kinds?: string[];
            /** Collections */
            collections?: string[];
            /** Doc Types */
            doc_types?: string[];
            /** Languages */
            languages?: string[];
            /** Templates */
            templates?: string[];
            /** Tags */
            tags?: string[];
            /**
             * Updatedat
             * @default
             */
            updatedAt: string;
        };
        /**
         * LedgerCostBreakdownOut
         * @description 账本花费拆成三段：命中输入 / 未命中输入 / 输出。
         */
        LedgerCostBreakdownOut: {
            /**
             * Cache Hit Cny
             * @description 命中缓存的输入 token 花费
             * @default 0
             */
            cache_hit_cny: number;
            /**
             * Cache Miss Cny
             * @description 未命中缓存的输入 token 花费
             * @default 0
             */
            cache_miss_cny: number;
            /**
             * Output Cny
             * @description 输出 token 花费
             * @default 0
             */
            output_cny: number;
        };
        /** LedgerDayOut */
        LedgerDayOut: {
            /**
             * Calls
             * @description 发出去的请求数，含失败
             */
            calls: number;
            /**
             * Failed Calls
             * @description 其中失败或被截断重试的请求
             * @default 0
             */
            failed_calls: number;
            /**
             * Tokens
             * @default 0
             */
            tokens: number;
            /**
             * Cache Hit Tokens
             * @description 输入里命中上下文缓存的 tokens
             * @default 0
             */
            cache_hit_tokens: number;
            /**
             * Cache Miss Tokens
             * @description 输入里未命中缓存的 tokens
             * @default 0
             */
            cache_miss_tokens: number;
            /**
             * Cache Hit Rate
             * @description 输入缓存命中率（百分数 0–100，仅按 hit/(hit+miss) 计）
             * @default 0
             */
            cache_hit_rate: number;
            /**
             * Cost Cny
             * @default 0
             */
            cost_cny: number;
            /** Date */
            date: string;
        };
        /** LedgerProviderOut */
        LedgerProviderOut: {
            /**
             * Calls
             * @description 发出去的请求数，含失败
             */
            calls: number;
            /**
             * Failed Calls
             * @description 其中失败或被截断重试的请求
             * @default 0
             */
            failed_calls: number;
            /**
             * Tokens
             * @default 0
             */
            tokens: number;
            /**
             * Cache Hit Tokens
             * @description 输入里命中上下文缓存的 tokens
             * @default 0
             */
            cache_hit_tokens: number;
            /**
             * Cache Miss Tokens
             * @description 输入里未命中缓存的 tokens
             * @default 0
             */
            cache_miss_tokens: number;
            /**
             * Cache Hit Rate
             * @description 输入缓存命中率（百分数 0–100，仅按 hit/(hit+miss) 计）
             * @default 0
             */
            cache_hit_rate: number;
            /**
             * Cost Cny
             * @default 0
             */
            cost_cny: number;
            /** Provider */
            provider: string;
        };
        /** LedgerPurposeOut */
        LedgerPurposeOut: {
            /**
             * Calls
             * @description 发出去的请求数，含失败
             */
            calls: number;
            /**
             * Failed Calls
             * @description 其中失败或被截断重试的请求
             * @default 0
             */
            failed_calls: number;
            /**
             * Tokens
             * @default 0
             */
            tokens: number;
            /**
             * Cache Hit Tokens
             * @description 输入里命中上下文缓存的 tokens
             * @default 0
             */
            cache_hit_tokens: number;
            /**
             * Cache Miss Tokens
             * @description 输入里未命中缓存的 tokens
             * @default 0
             */
            cache_miss_tokens: number;
            /**
             * Cache Hit Rate
             * @description 输入缓存命中率（百分数 0–100，仅按 hit/(hit+miss) 计）
             * @default 0
             */
            cache_hit_rate: number;
            /**
             * Cost Cny
             * @default 0
             */
            cost_cny: number;
            /**
             * Purpose
             * @description engine 主循环 | reading 理解层 | probe 探测 | title 标题 | enhance 增强 | skill 技能
             */
            purpose: string;
        };
        /**
         * MediaStatusOut
         * @description 媒体素材的识别状态（图片 OCR / 音视频转写）。
         */
        MediaStatusOut: {
            /**
             * Kind
             * @description image / transcript / audio / video
             */
            kind: string;
            /**
             * Label
             * @description 中文类别：图片 / 会议记录 / 会议录音 / 会议视频
             * @default
             */
            label: string;
            /**
             * Status
             * @description processing 识别中 / ready 可用 / failed 失败
             * @default ready
             */
            status: string;
            /**
             * Error
             * @description 失败原因（给人看的）
             * @default
             */
            error: string;
            /**
             * Retryable
             * @description 失败是否值得重试（缺组件也可以装完再试）
             * @default false
             */
            retryable: boolean;
            /**
             * Meta
             * @description 时长、句数、引擎等
             */
            meta?: {
                [key: string]: unknown;
            };
        };
        /** MessageOut */
        MessageOut: {
            /** Message Id */
            message_id: string;
            /** Thread Id */
            thread_id: string;
            /** Role */
            role: string;
            /** Content */
            content: string;
            /** Run Id */
            run_id?: string | null;
            /** Created At */
            created_at: string;
            /** Extra */
            extra?: {
                [key: string]: unknown;
            };
        };
        /** ModelBalanceOut */
        ModelBalanceOut: {
            /** Trace Id */
            trace_id: string;
            /**
             * Supported
             * @description 该供应商是否提供余额查询接口（DeepSeek 支持）
             */
            supported: boolean;
            /** Provider */
            provider: string;
            /**
             * Currency
             * @default CNY
             */
            currency: string;
            /**
             * Total Balance
             * @description 账户总余额
             */
            total_balance?: number | null;
            /**
             * Granted Balance
             * @description 赠送余额
             */
            granted_balance?: number | null;
            /**
             * Topped Up Balance
             * @description 充值余额
             */
            topped_up_balance?: number | null;
            /** Checked At */
            checked_at: string;
            /**
             * Reason
             * @description 不支持/查询失败的原因（脱敏）
             */
            reason?: string | null;
        };
        /** ModelCreateIn */
        ModelCreateIn: {
            /**
             * Id
             * @description 更新已有登记时传入
             */
            id?: string | null;
            /**
             * Provider
             * @description deepseek | qwen | glm | openai | 自定义
             */
            provider: string;
            /** Base Url */
            base_url?: string | null;
            /** Model */
            model?: string | null;
            /**
             * Api Key Ref
             * @description 只允许 env:NAME 形式；禁止明文 Key
             */
            api_key_ref?: string | null;
            /**
             * Priority
             * @default 100
             */
            priority: number;
            /**
             * Enabled
             * @default true
             */
            enabled: boolean;
        };
        /** ModelEnvelope */
        ModelEnvelope: {
            /** Id */
            id: string;
            /** Provider */
            provider: string;
            /** Base Url */
            base_url: string;
            /** Model */
            model: string;
            /**
             * Api Key Ref
             * @description Key 引用，如 env:DEEPSEEK_API_KEY（不返回明文）
             */
            api_key_ref: string;
            /**
             * Configured
             * @description 对应环境变量中的 Key 是否存在
             */
            configured: boolean;
            /** Enabled */
            enabled: boolean;
            /** Priority */
            priority: number;
            /**
             * Builtin
             * @description 是否来自环境变量内置配置
             * @default false
             */
            builtin: boolean;
            /**
             * Last Probe
             * @description 最近一次探测结果
             */
            last_probe?: {
                [key: string]: unknown;
            } | null;
            /** Extra */
            extra?: {
                [key: string]: unknown;
            };
            /** Trace Id */
            trace_id: string;
        };
        /**
         * ModelKeyDisconnectOut
         * @description 断开 Key 的回执：configured 恒为 false，persisted=false 说明 .env 删行失败。
         */
        ModelKeyDisconnectOut: {
            /** Trace Id */
            trace_id: string;
            /** Provider */
            provider: string;
            /** Api Key Ref */
            api_key_ref: string;
            /** Configured */
            configured: boolean;
            /** Disconnected */
            disconnected: boolean;
            /**
             * Persisted
             * @description 是否已从本地 .env 删掉该行（false 时用户需手动删除，Key 仍会随文件分发）
             */
            persisted: boolean;
        };
        /** ModelKeyIn */
        ModelKeyIn: {
            /**
             * Api Key
             * @description 供应商开放平台获取的 Key 明文；只落本地 .env，不回显
             */
            api_key: string;
            /**
             * Env Name
             * @description 可选：环境变量名（缺省按供应商约定，如 DEEPSEEK_API_KEY）
             */
            env_name?: string | null;
        };
        /** ModelKeyOut */
        ModelKeyOut: {
            /** Trace Id */
            trace_id: string;
            /** Provider */
            provider: string;
            /** Api Key Ref */
            api_key_ref: string;
            /** Configured */
            configured: boolean;
            /**
             * Masked
             * @description 掩码展示，如 sk-****abcd
             */
            masked: string;
            /**
             * Persisted
             * @description 是否已写入本地 .env（只读文件系统时为 false）
             */
            persisted: boolean;
        };
        /** ModelListOut */
        ModelListOut: {
            /** Trace Id */
            trace_id: string;
            /** Models */
            models: components["schemas"]["ModelOut"][];
        };
        /** ModelOut */
        ModelOut: {
            /** Id */
            id: string;
            /** Provider */
            provider: string;
            /** Base Url */
            base_url: string;
            /** Model */
            model: string;
            /**
             * Api Key Ref
             * @description Key 引用，如 env:DEEPSEEK_API_KEY（不返回明文）
             */
            api_key_ref: string;
            /**
             * Configured
             * @description 对应环境变量中的 Key 是否存在
             */
            configured: boolean;
            /** Enabled */
            enabled: boolean;
            /** Priority */
            priority: number;
            /**
             * Builtin
             * @description 是否来自环境变量内置配置
             * @default false
             */
            builtin: boolean;
            /**
             * Last Probe
             * @description 最近一次探测结果
             */
            last_probe?: {
                [key: string]: unknown;
            } | null;
            /** Extra */
            extra?: {
                [key: string]: unknown;
            };
        };
        /** ModelTestOut */
        ModelTestOut: {
            /** Trace Id */
            trace_id: string;
            /** Ok */
            ok: boolean;
            /** Provider */
            provider: string;
            /** Model */
            model: string;
            /** Api Key Ref */
            api_key_ref: string;
            /** Latency Ms */
            latency_ms: number;
            /** Returned Model */
            returned_model?: string | null;
            /**
             * Reason
             * @description 失败原因（脱敏，不含 Key）
             */
            reason?: string | null;
        };
        /** ProjectCreateIn */
        ProjectCreateIn: {
            /**
             * Path
             * @description 文件夹绝对路径
             */
            path: string;
            /**
             * Name
             * @description 项目名，缺省用文件夹名
             */
            name?: string | null;
        };
        /** ProjectUpdateIn */
        ProjectUpdateIn: {
            /** Name */
            name?: string | null;
            /** Pinned */
            pinned?: boolean | null;
        };
        /**
         * PromptEnhanceIn
         * @description 输入框右侧「增强提示词」的入参：就取当前输入框里的原文。
         */
        PromptEnhanceIn: {
            /**
             * Text
             * @description 当前输入框里的需求原文（上限 4000 字）
             */
            text: string;
            /**
             * Output Format
             * @description 期望的产物格式（docx | pdf | xlsx | pptx | txt），只作为改写提示，不改变产物
             */
            output_format?: string | null;
            /**
             * Thread Id
             * @description 当前会话 id：只用来带上会话标题与已上传素材（文件名 + 正文开头一段），让改写贴着这份材料（不读消息正文）
             */
            thread_id?: string | null;
        };
        /** PromptEnhanceOut */
        PromptEnhanceOut: {
            /** Trace Id */
            trace_id: string;
            /**
             * Text
             * @description 增强后的提示词（直接替换输入框内容）
             */
            text: string;
            /**
             * Source
             * @description 来源：model（模型改写）| rules（本地规则补全）
             */
            source: string;
            /**
             * Model
             * @description 实际使用的模型名；rules 时为空串
             * @default
             */
            model: string;
            /**
             * Note
             * @description 给用户的一句说明（本地补全时解释为什么）
             * @default
             */
            note: string;
            /**
             * Additions
             * @description 这次补了哪些维度（输出格式 / 结构 / 篇幅 / 约束），用于在界面上说明改了什么
             */
            additions?: string[];
        };
        /** RunCancelOut */
        RunCancelOut: {
            /** Trace Id */
            trace_id: string;
            /** Run Id */
            run_id: string;
            /**
             * Cancelled
             * @description 本次是否真正中断了运行
             */
            cancelled: boolean;
            /**
             * Status
             * @description 取消后（或原本）的运行状态
             */
            status: string;
            /**
             * Idempotent
             * @description 重复取消时为 true
             */
            idempotent: boolean;
        };
        /** RunCodeIn */
        RunCodeIn: {
            /** Code */
            code: string;
            /**
             * Language
             * @default python
             */
            language: string;
        };
        /** RunCodeOut */
        RunCodeOut: {
            /** Trace Id */
            trace_id: string;
            /** Ok */
            ok: boolean;
            /** Stdout */
            stdout: string;
            /** Stderr */
            stderr: string;
            /** Exit Code */
            exit_code: number | null;
            /** Duration Ms */
            duration_ms: number;
            /** Timed Out */
            timed_out: boolean;
            /** Truncated */
            truncated: boolean;
            /** Interpreter */
            interpreter: string;
        };
        /** RunEnvelope */
        RunEnvelope: {
            /** Run Id */
            run_id: string;
            /** Thread Id */
            thread_id: string;
            /**
             * Status
             * @description running | completed | rejected | failed | cancelled
             */
            status: string;
            /** Mode */
            mode: string;
            /** Engine */
            engine: string;
            /** Provider */
            provider: string;
            /** Model */
            model: string;
            /** Tokens */
            tokens: number;
            /** Cost Cny */
            cost_cny: number;
            /** Started At */
            started_at: string;
            /** Finished At */
            finished_at?: string | null;
            /** Error Code */
            error_code?: string | null;
            /** Extra */
            extra?: {
                [key: string]: unknown;
            };
            /** Trace Id */
            trace_id: string;
        };
        /** RunEventOut */
        RunEventOut: {
            /** Seq */
            seq: number;
            /** Event */
            event: string;
            /** Data */
            data: {
                [key: string]: unknown;
            };
            /** Created At */
            created_at: string;
        };
        /** RunEventsOut */
        RunEventsOut: {
            /** Trace Id */
            trace_id: string;
            /** Run Id */
            run_id: string;
            /** Events */
            events: components["schemas"]["RunEventOut"][];
        };
        /** RunListOut */
        RunListOut: {
            /** Trace Id */
            trace_id: string;
            /** Runs */
            runs: components["schemas"]["RunOut"][];
            /**
             * Total
             * @default 0
             */
            total: number;
            /**
             * Page
             * @default 1
             */
            page: number;
            /**
             * Page Size
             * @default 20
             */
            page_size: number;
        };
        /** RunOut */
        RunOut: {
            /** Run Id */
            run_id: string;
            /** Thread Id */
            thread_id: string;
            /**
             * Status
             * @description running | completed | rejected | failed | cancelled
             */
            status: string;
            /** Mode */
            mode: string;
            /** Engine */
            engine: string;
            /** Provider */
            provider: string;
            /** Model */
            model: string;
            /** Tokens */
            tokens: number;
            /** Cost Cny */
            cost_cny: number;
            /** Started At */
            started_at: string;
            /** Finished At */
            finished_at?: string | null;
            /** Error Code */
            error_code?: string | null;
            /** Extra */
            extra?: {
                [key: string]: unknown;
            };
        };
        /** RunRequestIn */
        RunRequestIn: {
            /**
             * Message
             * @default
             */
            message: string;
            /**
             * Mode
             * @description mock | real；缺省按配置
             */
            mode?: string | null;
            /**
             * Output Format
             * @description 产物格式：docx | pdf | xlsx | pptx | txt；缺省时与首个上传素材同格式，无素材时 docx
             */
            output_format?: string | null;
            /**
             * Run Id
             * @description 断线续传：配合 Last-Event-ID / after 回放该运行事件
             */
            run_id?: string | null;
            /**
             * Project Id
             * @description 左栏选中的项目 ID：本轮把项目里的文档作为素材一起交给 Agent
             */
            project_id?: string | null;
            /**
             * Project Files
             * @description 只带项目里的这些文件（相对路径）；缺省带最近修改的若干文档
             */
            project_files?: string[] | null;
            /**
             * Approval Mode
             * @description 审批策略：always_ask（高风险一律问）| risky（按设置的规则，默认）| all_allow（全权交给 Agent，不再打断）
             */
            approval_mode?: string | null;
            /**
             * Attachment Ids
             * @description 本轮使用的附件 ID（会话内上传的素材）；缺省表示沿用该会话全部素材（兼容旧客户端）
             */
            attachment_ids?: string[] | null;
            /**
             * Doc Style
             * @description 本轮文档格式（用户在输入区「文档格式」里点的那几项）：font（中文字体）/ font_en / size（字号，如 12 或「小四」）/ bold / italic / underline / line（行距，如 1.5 或「固定值28磅」）/ indent_chars（首行缩进字符数）/ align（justify/left/center/right）。缺省表示不干预，由 Agent 按版式预设决定
             */
            doc_style?: {
                [key: string]: unknown;
            } | null;
            /**
             * Locale
             * @description 界面语言：zh | en。英文界面下，无论用户消息用中文还是英文，Agent 面向用户的回复都必须使用英文，自动会话标题也用英文生成
             */
            locale?: string | null;
            /**
             * Reasoning Effort
             * @description 模型推理强度：low（默认）| high | max（兼容旧档 medium→high）。DeepSeek 供应商会真实下发 reasoning_effort，其他供应商不支持时忽略
             */
            reasoning_effort?: string | null;
        };
        /**
         * SavePackageOut
         * @description 「保存到下载文件夹」的结果：不走浏览器下载，由本机服务直接落盘。
         */
        SavePackageOut: {
            /** Trace Id */
            trace_id: string;
            /**
             * Saved
             * @description 安装包是否已经在本机下载文件夹里
             */
            saved: boolean;
            /**
             * Reused
             * @description 下载文件夹里已有同一份安装包，没有重复复制
             */
            reused: boolean;
            /**
             * Filename
             * @description 保存后的文件名
             */
            filename: string;
            /**
             * Size
             * @description 字节数
             */
            size: number;
            /**
             * Path
             * @description 保存到本机磁盘的完整路径
             */
            path: string;
            /**
             * Folder
             * @description 所在文件夹
             */
            folder: string;
        };
        /** SettingSecretOut */
        SettingSecretOut: {
            /** Configured */
            configured: boolean;
            /**
             * Ref
             * @description 密钥环境变量引用，如 env:DASHSCOPE_API_KEY
             */
            ref: string;
            /**
             * Via
             * @description 兼容回退来源，如 env:OPENAI_API_KEY
             */
            via?: string | null;
        };
        /** SettingsOut */
        SettingsOut: {
            /** Trace Id */
            trace_id: string;
            /**
             * Engine
             * @description 引擎：mock | real | deepagents
             */
            engine: string;
            /**
             * Approval Rules
             * @description 需审批工具列表
             */
            approval_rules: string[];
            /** Mock Mode */
            mock_mode: boolean;
            /** Model Provider */
            model_provider: string;
            /** Model Name */
            model_name: string;
            /** Fallback Chain */
            fallback_chain: string[];
            /** Max Upload Mb */
            max_upload_mb: number;
            /** Model Timeout Seconds */
            model_timeout_seconds: number;
            /** Approval Timeout Seconds */
            approval_timeout_seconds: number;
            /** Feature Flags */
            feature_flags?: {
                [key: string]: unknown;
            };
            /**
             * Sources
             * @description 每个可配置项的来源：db | env | default
             * @example {
             *       "approval_rules": "db",
             *       "model_provider": "env"
             *     }
             */
            sources: {
                [key: string]: string;
            };
            /**
             * Env Hints
             * @description 对应环境变量名
             * @example {
             *       "model_provider": "MODEL_PROVIDER"
             *     }
             */
            env_hints: {
                [key: string]: string;
            };
            /**
             * Secrets
             * @description 模型 Key 只返回引用，不返回明文
             */
            secrets: {
                [key: string]: components["schemas"]["SettingSecretOut"];
            };
            /** Database Url */
            database_url: string;
            /** Upload Dir */
            upload_dir: string;
            /** Artifact Dir */
            artifact_dir: string;
            /** Log Level */
            log_level: string;
            /** Environment */
            environment: string;
        };
        /** SettingsUpdateIn */
        SettingsUpdateIn: {
            /**
             * Engine
             * @description mock | real | deepagents
             */
            engine?: string | null;
            /** Approval Rules */
            approval_rules?: string | string[] | null;
            /** Mock Mode */
            mock_mode?: boolean | null;
            /** Model Provider */
            model_provider?: string | null;
            /** Model Name */
            model_name?: string | null;
            /** Fallback Chain */
            fallback_chain?: string | string[] | null;
            /** Max Upload Mb */
            max_upload_mb?: number | null;
            /** Model Timeout Seconds */
            model_timeout_seconds?: number | null;
            /** Approval Timeout Seconds */
            approval_timeout_seconds?: number | null;
            /** Feature Flags */
            feature_flags?: {
                [key: string]: unknown;
            } | null;
        };
        /** SkillCatalogOut */
        SkillCatalogOut: {
            /** Trace Id */
            trace_id: string;
            /** Skills */
            skills: components["schemas"]["CatalogSkillOut"][];
            /**
             * Categories
             * @description 技能库里出现过的分类，按首见顺序去重
             */
            categories: string[];
        };
        /**
         * SkillDetailOut
         * @description 技能详情：列表里只带元信息，正文按需取——点「查看详细」才拉。
         */
        SkillDetailOut: {
            /** Trace Id */
            trace_id: string;
            /** Name */
            name: string;
            /**
             * Slug
             * @description 技能目录名（技能库条目按它安装）
             * @default
             */
            slug: string;
            /**
             * Title
             * @default
             */
            title: string;
            /**
             * Description
             * @default
             */
            description: string;
            /** Triggers */
            triggers?: string[];
            /**
             * Enabled
             * @default true
             */
            enabled: boolean;
            /**
             * Installed
             * @description 是否已在 app/skills（技能库条目为 False）
             * @default true
             */
            installed: boolean;
            /**
             * Category
             * @default
             */
            category: string;
            /**
             * Icon
             * @default
             */
            icon: string;
            /**
             * Badge
             * @default
             */
            badge: string;
            /**
             * Source
             * @default
             */
            source: string;
            /**
             * License
             * @default
             */
            license: string;
            /**
             * Stars
             * @default 0
             */
            stars: number;
            /**
             * Content Chars
             * @default 0
             */
            content_chars: number;
            /**
             * Content
             * @description SKILL.md 正文（不含 frontmatter）
             * @default
             */
            content: string;
        };
        /**
         * SkillDraftIn
         * @description 「让模型帮你写」的输入：一句话说清这张便签要干什么。
         */
        SkillDraftIn: {
            /**
             * Idea
             * @description 用一句大白话说想要的效果，例如「把录音转成会议纪要，只留结论和待办」
             */
            idea: string;
        };
        /** SkillDraftOut */
        SkillDraftOut: {
            /** Trace Id */
            trace_id: string;
            /**
             * Markdown
             * @description 完整的 SKILL.md 文本，可直接拿去导入
             */
            markdown: string;
            /**
             * Name
             * @description 技能内部标识（同名会自动加数字后缀）
             */
            name: string;
            /** Title */
            title: string;
            /** Description */
            description: string;
            /** Triggers */
            triggers: string[];
            /**
             * Model
             * @description 生成用的模型；本地骨架时为空串
             * @default
             */
            model: string;
            /**
             * Source
             * @description model = 模型写的；local = 没模型时的本地骨架
             */
            source: string;
            /**
             * Note
             * @description 给用户看的一句说明（要不要改、怎么改）
             * @default
             */
            note: string;
        };
        /**
         * SkillGithubImportIn
         * @description 从 GitHub 拉开源技能的请求。
         */
        SkillGithubImportIn: {
            /**
             * Repo
             * @description 仓库地址，如 owner/repo、owner/repo@分支，或 GitHub 完整 URL
             */
            repo: string;
            /**
             * Skill
             * @description 只导入这一个技能（填技能目录名）；留空则导入仓库里全部技能
             * @default
             */
            skill: string;
            /**
             * Target
             * @description catalog=进技能库（默认，要点了才生效）；installed=直接装上并启用
             * @default catalog
             */
            target: string;
            /**
             * Install
             * @description false 时只拉取并审查、不落盘，先看审查结论再决定
             * @default true
             */
            install: boolean;
        };
        /** SkillGithubImportOut */
        SkillGithubImportOut: {
            /** Trace Id */
            trace_id: string;
            /** Repo */
            repo: string;
            /** Target */
            target: string;
            /** Imported */
            imported?: components["schemas"]["SkillGithubItemOut"][];
            /** Results */
            results?: components["schemas"]["SkillGithubItemOut"][];
        };
        /** SkillGithubItemOut */
        SkillGithubItemOut: {
            /** Name */
            name: string;
            /**
             * Title
             * @default
             */
            title: string;
            /**
             * Slug
             * @default
             */
            slug: string;
            /**
             * Verdict
             * @description pass / warn / fail
             * @default pass
             */
            verdict: string;
            /**
             * Passed
             * @default true
             */
            passed: boolean;
            /** Issues */
            issues?: components["schemas"]["SkillReviewIssueOut"][];
            /**
             * Content Chars
             * @default 0
             */
            content_chars: number;
            /** Triggers */
            triggers?: string[];
            /**
             * Category
             * @default
             */
            category: string;
            /**
             * Source
             * @default
             */
            source: string;
            /**
             * License
             * @default
             */
            license: string;
            /**
             * Installed
             * @default false
             */
            installed: boolean;
            /**
             * Skipped
             * @description 没装上的原因
             * @default
             */
            skipped: string;
            /**
             * Description
             * @default
             */
            description: string;
            /** Dependencies */
            dependencies?: string[];
            /** Missing Dependencies */
            missing_dependencies?: string[];
        };
        /** SkillInstallOut */
        SkillInstallOut: {
            /** Trace Id */
            trace_id: string;
            /** Name */
            name: string;
            /** Slug */
            slug: string;
            skill?: components["schemas"]["SkillOut"] | null;
        };
        /** SkillListOut */
        SkillListOut: {
            /** Trace Id */
            trace_id: string;
            /** Skills */
            skills: components["schemas"]["SkillOut"][];
            /**
             * Prompt Chars
             * @description 当前运行时提示词长度，启停技能后立即变化
             */
            prompt_chars: number;
        };
        /** SkillOut */
        SkillOut: {
            /** Name */
            name: string;
            /**
             * Title
             * @description 展示名（frontmatter 的 title，缺省回落 name）
             * @default
             */
            title: string;
            /** Description */
            description: string;
            /** Triggers */
            triggers?: string[];
            /** Enabled */
            enabled: boolean;
            /**
             * Category
             * @description 技能分类，技能页的分类筛选用它
             * @default
             */
            category: string;
            /**
             * Icon
             * @description 图标键（doc/sheet/minutes/retro/shield/book），前端映射成图标
             * @default
             */
            icon: string;
            /**
             * Badge
             * @description 角标文案（必备精选 / 新功能推荐 / 开源），空串表示没有
             * @default
             */
            badge: string;
            /**
             * Source
             * @description 来源（开源仓库），外部技能才有
             * @default
             */
            source: string;
            /**
             * License
             * @description 许可证（Apache-2.0 等），外部技能才有
             * @default
             */
            license: string;
            /**
             * Stars
             * @description 上游仓库星标；0 表示没有统计
             * @default 0
             */
            stars: number;
            /**
             * Content Chars
             * @default 0
             */
            content_chars: number;
        };
        /** SkillPatchIn */
        SkillPatchIn: {
            /** Enabled */
            enabled: boolean;
        };
        /** SkillPatchOut */
        SkillPatchOut: {
            /** Trace Id */
            trace_id: string;
            /** Name */
            name: string;
            /** Enabled */
            enabled: boolean;
            /** Prompt Chars */
            prompt_chars: number;
        };
        /** SkillReviewIssueOut */
        SkillReviewIssueOut: {
            /** Code */
            code: string;
            /** Message */
            message: string;
            /**
             * Severity
             * @description fail / warn
             * @default warn
             */
            severity: string;
        };
        /** StorageBrowseMkdirIn */
        StorageBrowseMkdirIn: {
            /**
             * Path
             * @description 在哪个目录下新建
             */
            path: string;
            /**
             * Name
             * @description 新文件夹名（不能含路径分隔符）
             */
            name: string;
        };
        /** StorageRevealIn */
        StorageRevealIn: {
            /**
             * Kind
             * @description uploads | artifacts
             * @enum {string}
             */
            kind: "uploads" | "artifacts";
        };
        /** StorageSetIn */
        StorageSetIn: {
            /**
             * Kind
             * @description uploads | artifacts
             * @enum {string}
             */
            kind: "uploads" | "artifacts";
            /**
             * Path
             * @description 新的绝对路径；传 null / 空字符串表示恢复默认目录
             */
            path?: string | null;
        };
        /** SubagentListOut */
        SubagentListOut: {
            /** Trace Id */
            trace_id: string;
            /** Subagents */
            subagents: components["schemas"]["SubagentOut"][];
        };
        /** SubagentOut */
        SubagentOut: {
            /** Name */
            name: string;
            /** Description */
            description: string;
            /** Tools */
            tools?: string[];
            /** Status */
            status: string;
            /** Step Limit */
            step_limit: number;
        };
        /** TemplateCreateIn */
        TemplateCreateIn: {
            /** Id */
            id?: string | null;
            /** Name */
            name: string;
            /**
             * Description
             * @default
             */
            description: string;
            /**
             * Sections
             * @description 小节顺序与数据来源映射
             * @example [
             *       {
             *         "heading": "本周进展",
             *         "source": "progress"
             *       }
             *     ]
             */
            sections: components["schemas"]["TemplateSectionOut"][];
        };
        /** TemplateEnvelope */
        TemplateEnvelope: {
            /** Id */
            id: string;
            /** Name */
            name: string;
            /**
             * Description
             * @default
             */
            description: string;
            /**
             * Builtin
             * @default false
             */
            builtin: boolean;
            /**
             * Enabled
             * @default true
             */
            enabled: boolean;
            /** Sections */
            sections?: components["schemas"]["TemplateSectionOut"][];
            /** Trace Id */
            trace_id: string;
        };
        /** TemplateListOut */
        TemplateListOut: {
            /** Trace Id */
            trace_id: string;
            /** Templates */
            templates: components["schemas"]["TemplateOut"][];
        };
        /** TemplateOut */
        TemplateOut: {
            /** Id */
            id: string;
            /** Name */
            name: string;
            /**
             * Description
             * @default
             */
            description: string;
            /**
             * Builtin
             * @default false
             */
            builtin: boolean;
            /**
             * Enabled
             * @default true
             */
            enabled: boolean;
            /** Sections */
            sections?: components["schemas"]["TemplateSectionOut"][];
        };
        /** TemplateRenderOut */
        TemplateRenderOut: {
            /** Trace Id */
            trace_id: string;
            /** Run Id */
            run_id: string;
            /** Template */
            template: string;
            artifact: components["schemas"]["ArtifactOut"];
        };
        /** TemplateSectionOut */
        TemplateSectionOut: {
            /** Heading */
            heading: string;
            /**
             * Source
             * @description summary | progress | data | risk | plan
             */
            source: string;
        };
        /**
         * ThinkingHistoryOut
         * @description 历史思考：刷新/切会话后还原「深度思考 + 思路」两条通道。
         */
        ThinkingHistoryOut: {
            /** Run Id */
            run_id: string;
            /** Message Id */
            message_id?: string | null;
            /** Kind */
            kind: string;
            /** Content */
            content: string;
            /** Step Index */
            step_index?: number | null;
            /** Started At */
            started_at?: string | null;
            /** Ended At */
            ended_at?: string | null;
            /** Created At */
            created_at: string;
        };
        /** ThreadBulkDeleteIn */
        ThreadBulkDeleteIn: {
            /**
             * Thread Ids
             * @description 要软删的会话 ID（1–200 个；不存在的 ID 忽略，不报错）
             */
            thread_ids: string[];
        };
        /** ThreadBulkDeleteOut */
        ThreadBulkDeleteOut: {
            /**
             * Trace Id
             * @description 请求追踪 ID
             */
            trace_id: string;
            /**
             * Deleted
             * @description 真正被软删的会话数（已删/不存在的 ID 不计）
             */
            deleted: number;
        };
        /** ThreadCreateIn */
        ThreadCreateIn: {
            /**
             * Title
             * @description 会话标题，缺省为『新会话』
             */
            title?: string | null;
        };
        /** ThreadCreateOut */
        ThreadCreateOut: {
            /** Thread Id */
            thread_id: string;
            /** Title */
            title: string;
            /** Created At */
            created_at: string;
            /** Updated At */
            updated_at: string;
            /**
             * Pinned
             * @default false
             */
            pinned: boolean;
            /**
             * Message Count
             * @default 0
             */
            message_count: number;
            /**
             * Artifact Count
             * @default 0
             */
            artifact_count: number;
            /** Trace Id */
            trace_id: string;
        };
        /** ThreadDetailEnvelope */
        ThreadDetailEnvelope: {
            /** Thread Id */
            thread_id: string;
            /** Title */
            title: string;
            /** Created At */
            created_at: string;
            /** Updated At */
            updated_at: string;
            /**
             * Pinned
             * @default false
             */
            pinned: boolean;
            /**
             * Message Count
             * @default 0
             */
            message_count: number;
            /**
             * Artifact Count
             * @default 0
             */
            artifact_count: number;
            /** Messages */
            messages?: components["schemas"]["MessageOut"][];
            /** Artifacts */
            artifacts?: components["schemas"]["ArtifactOut"][];
            /**
             * Uploads
             * @description 本会话的素材文件
             */
            uploads?: components["schemas"]["UploadItemOut"][];
            /**
             * Thinking
             * @description 按轮留存的深度思考原文与「思路」微输出
             */
            thinking?: components["schemas"]["ThinkingHistoryOut"][];
            /**
             * Tools
             * @description 按轮留存的工具调用（含网页来源），刷新后仍能还原明细
             */
            tools?: components["schemas"]["ToolHistoryOut"][];
            /** Trace Id */
            trace_id: string;
        };
        /** ThreadListOut */
        ThreadListOut: {
            /** Trace Id */
            trace_id: string;
            /** Threads */
            threads: components["schemas"]["ThreadOut"][];
            /**
             * Total
             * @description 过滤后总数
             * @default 0
             */
            total: number;
            /**
             * Page
             * @default 1
             */
            page: number;
            /**
             * Page Size
             * @default 20
             */
            page_size: number;
        };
        /** ThreadOut */
        ThreadOut: {
            /** Thread Id */
            thread_id: string;
            /** Title */
            title: string;
            /** Created At */
            created_at: string;
            /** Updated At */
            updated_at: string;
            /**
             * Pinned
             * @default false
             */
            pinned: boolean;
            /**
             * Message Count
             * @default 0
             */
            message_count: number;
            /**
             * Artifact Count
             * @default 0
             */
            artifact_count: number;
        };
        /** ThreadReorderIn */
        ThreadReorderIn: {
            /**
             * Thread Ids
             * @description 按新顺序排好的会话 ID（从前往后）；顺序写入 threads.sort_index
             */
            thread_ids: string[];
        };
        /** ThreadReorderOut */
        ThreadReorderOut: {
            /** Trace Id */
            trace_id: string;
            /**
             * Reordered
             * @description 真正写进库的会话条数
             * @default 0
             */
            reordered: number;
        };
        /** ThreadUpdateIn */
        ThreadUpdateIn: {
            /**
             * Title
             * @description 重命名（非空）
             */
            title?: string | null;
            /**
             * Pinned
             * @description 是否置顶
             */
            pinned?: boolean | null;
        };
        /**
         * ToolHistoryOut
         * @description 历史工具调用：刷新后还原工具明细与网页来源卡。
         *
         *     只回传展示需要的字段；网页正文、代码输出这类大字段不进会话详情。
         */
        ToolHistoryOut: {
            /** Run Id */
            run_id: string;
            /** Tool */
            tool: string;
            /** Ok */
            ok: boolean;
            /**
             * Skipped
             * @default false
             */
            skipped: boolean;
            /**
             * Risk
             * @default low
             */
            risk: string;
            /**
             * Summary
             * @default
             */
            summary: string;
            /**
             * Duration Ms
             * @default 0
             */
            duration_ms: number;
            /** Input */
            input?: {
                [key: string]: unknown;
            };
            /** Output */
            output?: {
                [key: string]: unknown;
            };
            /** Artifact Id */
            artifact_id?: string | null;
            /** Error */
            error?: {
                [key: string]: unknown;
            } | null;
            /** Step */
            step?: number | null;
            /** Created At */
            created_at: string;
        };
        /** ToolListOut */
        ToolListOut: {
            /** Trace Id */
            trace_id: string;
            /** Tools */
            tools: components["schemas"]["ToolOut"][];
        };
        /** ToolOut */
        ToolOut: {
            /** Name */
            name: string;
            /** Description */
            description: string;
            /** Risk */
            risk: string;
            /** Schema */
            schema: {
                [key: string]: unknown;
            };
            /**
             * Enabled
             * @description 是否启用；停用后不会出现在给模型的工具清单里
             * @default true
             */
            enabled: boolean;
        };
        /** ToolPatchIn */
        ToolPatchIn: {
            /** Enabled */
            enabled: boolean;
        };
        /** ToolPatchOut */
        ToolPatchOut: {
            /** Trace Id */
            trace_id: string;
            /** Name */
            name: string;
            /** Enabled */
            enabled: boolean;
            /**
             * Disabled
             * @description 当前所有被停用的工具名
             */
            disabled?: string[];
        };
        /** TranslateIn */
        TranslateIn: {
            /** Texts */
            texts?: string[];
            /**
             * Target
             * @default en
             */
            target: string;
        };
        /** TranslateOut */
        TranslateOut: {
            /** Trace Id */
            trace_id: string;
            /** Translations */
            translations: {
                [key: string]: string;
            };
        };
        /** UpdateCheckOut */
        UpdateCheckOut: {
            /** Trace Id */
            trace_id: string;
            /**
             * Current Version
             * @description 后端版本（与 /health 同源）
             */
            current_version: string;
            /**
             * Latest Version
             * @description 服务端版本；本机部署下与 current_version 相同
             */
            latest_version: string;
            /**
             * Current Build
             * @description 前端报上来的构建号（截断到 8 位）；空串表示未提供
             */
            current_build: string;
            /**
             * Latest Build
             * @description 服务端 dist 当前构建号（截断到 8 位）；空串表示没构建
             */
            latest_build: string;
            /**
             * Has Update
             * @description 页面跑的构建是否落后于服务端 dist
             */
            has_update: boolean;
            /** Checked At */
            checked_at: string;
            /**
             * Built At
             * @description dist/index.html 的构建时间（本地时区）
             */
            built_at: string;
            /**
             * Notes
             * @description 一句人话结论
             */
            notes: string;
            /**
             * Reload Hint
             * @description 有更新时的刷新提示；无更新为空串
             */
            reload_hint: string;
        };
        /** UploadItemOut */
        UploadItemOut: {
            /** File Id */
            file_id: string;
            /** Artifact Id */
            artifact_id: string;
            /** Filename */
            filename: string;
            /** Size */
            size: number;
            /**
             * Type
             * @description 扩展名（不含点）
             */
            type: string;
            /** Ext */
            ext: string;
            /**
             * Chars
             * @description 解析后字数
             */
            chars: number;
            /** Parsed */
            parsed: boolean;
            /**
             * Status
             * @description processing 识别中 / ready 可用 / failed 失败
             * @default ready
             */
            status: string;
            /**
             * Note
             * @description 收下了但读不出文字时的说明（旧版 .doc、压缩包等），parsed 会是 false
             */
            note?: string | null;
            /** @description 媒体素材类别与识别状态 */
            media?: components["schemas"]["MediaStatusOut"] | null;
            /**
             * Text Preview
             * @description 解析文本前 200 字预览
             * @default
             */
            text_preview: string;
            /**
             * Created At
             * @description 上传时间（会话详情的素材列表会带）
             */
            created_at?: string | null;
        };
        /**
         * UploadResultOut
         * @description 兼容 v0.1 单文件响应（顶层为第一个文件字段），并追加 files 列表。
         */
        UploadResultOut: {
            /** File Id */
            file_id: string;
            /** Artifact Id */
            artifact_id: string;
            /** Filename */
            filename: string;
            /** Size */
            size: number;
            /**
             * Type
             * @description 扩展名（不含点）
             */
            type: string;
            /** Ext */
            ext: string;
            /**
             * Chars
             * @description 解析后字数
             */
            chars: number;
            /** Parsed */
            parsed: boolean;
            /**
             * Status
             * @description processing 识别中 / ready 可用 / failed 失败
             * @default ready
             */
            status: string;
            /**
             * Note
             * @description 收下了但读不出文字时的说明（旧版 .doc、压缩包等），parsed 会是 false
             */
            note?: string | null;
            /** @description 媒体素材类别与识别状态 */
            media?: components["schemas"]["MediaStatusOut"] | null;
            /**
             * Text Preview
             * @description 解析文本前 200 字预览
             * @default
             */
            text_preview: string;
            /**
             * Created At
             * @description 上传时间（会话详情的素材列表会带）
             */
            created_at?: string | null;
            /** Trace Id */
            trace_id: string;
            /**
             * Files
             * @description 本次上传的全部文件
             */
            files: components["schemas"]["UploadItemOut"][];
        };
        /** UsageDayOut */
        UsageDayOut: {
            /** Date */
            date: string;
            /** Runs */
            runs: number;
            /** Tokens */
            tokens: number;
            /** Cost Cny */
            cost_cny: number;
            /** Elapsed Ms */
            elapsed_ms: number;
            /**
             * Calls
             * @description 当天发生的大模型计费请求次数
             * @default 0
             */
            calls: number;
            /**
             * Mock Runs
             * @description 当天本地 mock 运行数（不计费）
             * @default 0
             */
            mock_runs: number;
        };
        /**
         * UsageLedgerOut
         * @description 全量调用账本：**这一栏才接近供应商控制台的口径**。
         *
         *     差异来源是设计使然而非缺陷：`runs` 口径只统计运行内成功的调用；
         *     账本还包括探测 / 标题 / 提示词增强 / 技能起草这些不属于任何 run 的请求，
         *     以及失败与重试（失败的请求对面也收，只是没给 usage）。
         */
        UsageLedgerOut: {
            /**
             * Calls
             * @description 账本里的请求总数（含失败）
             */
            calls: number;
            /**
             * Failed Calls
             * @description 失败或重试的请求数
             * @default 0
             */
            failed_calls: number;
            /**
             * Tokens
             * @default 0
             */
            tokens: number;
            /**
             * Input Tokens
             * @default 0
             */
            input_tokens: number;
            /**
             * Output Tokens
             * @default 0
             */
            output_tokens: number;
            /**
             * Cache Hit Tokens
             * @default 0
             */
            cache_hit_tokens: number;
            /**
             * Cache Miss Tokens
             * @default 0
             */
            cache_miss_tokens: number;
            /**
             * Cache Hit Rate
             * @description 输入缓存命中率（百分数 0–100）= 命中 /（命中 + 未命中）
             * @default 0
             */
            cache_hit_rate: number;
            /**
             * Cache Saved Cny
             * @description 因缓存命中相对「全部按未命中计价」节省的输入费用（元）
             * @default 0
             */
            cache_saved_cny: number;
            /**
             * Cost Cny
             * @description 按现价重算的估算金额
             * @default 0
             */
            cost_cny: number;
            /** @description 花费构成：命中输入 / 未命中输入 / 输出各占多少钱 */
            cost_breakdown?: components["schemas"]["LedgerCostBreakdownOut"];
            /**
             * Since
             * @description 账本最早一条记录的时间；此前的历史请求没有账可查，对不回来
             */
            since?: string | null;
            /** By Purpose */
            by_purpose?: components["schemas"]["LedgerPurposeOut"][];
            /** By Provider */
            by_provider?: components["schemas"]["LedgerProviderOut"][];
            /** By Day */
            by_day?: components["schemas"]["LedgerDayOut"][];
        };
        /** UsageModelOut */
        UsageModelOut: {
            /** Model */
            model: string;
            /** Runs */
            runs: number;
            /** Tokens */
            tokens: number;
            /** Cost Cny */
            cost_cny: number;
        };
        /** UsageOut */
        UsageOut: {
            /** Trace Id */
            trace_id: string;
            /** Thread Id */
            thread_id?: string | null;
            /**
             * Range
             * @description 7d | 30d | today | all
             * @default 7d
             */
            range: string;
            /** Since */
            since?: string | null;
            /** Runs */
            runs: number;
            /**
             * Real Runs
             * @description 真实模型调用运行数（会产生费用）
             * @default 0
             */
            real_runs: number;
            /**
             * Mock Runs
             * @description 本地 mock 运行数（不计费）
             * @default 0
             */
            mock_runs: number;
            /**
             * Calls
             * @description 运行内已记账的真实请求数（一次运行可含多次调用）；不含运行外请求与失败重试
             * @default 0
             */
            calls: number;
            /**
             * Tokens
             * @description 只统计真实调用的 tokens
             */
            tokens: number;
            /**
             * Cost Cny
             * @description 只统计真实调用的成本；按当前价目表重算，mock 不计费
             */
            cost_cny: number;
            /**
             * Cache Hit Tokens
             * @description 输入里命中上下文缓存的 tokens
             * @default 0
             */
            cache_hit_tokens: number;
            /**
             * Cache Miss Tokens
             * @description 输入里未命中缓存的 tokens（按全价计）
             * @default 0
             */
            cache_miss_tokens: number;
            /** @description 全量调用账本（含 run 外调用与失败重试）；None = 账本不可用 */
            ledger?: components["schemas"]["UsageLedgerOut"] | null;
            /**
             * Price Note
             * @description 成本口径说明：单价、高峰/闲时
             * @default
             */
            price_note: string;
            /** Elapsed Ms */
            elapsed_ms: number;
            /** Avg Elapsed Ms */
            avg_elapsed_ms: number;
            /** By Status */
            by_status: {
                [key: string]: number;
            };
            /** By Provider */
            by_provider?: components["schemas"]["UsageProviderOut"][];
            /** By Model */
            by_model?: components["schemas"]["UsageModelOut"][];
            /** By Day */
            by_day: components["schemas"]["UsageDayOut"][];
        };
        /** UsageProviderOut */
        UsageProviderOut: {
            /** Provider */
            provider: string;
            /** Runs */
            runs: number;
            /** Tokens */
            tokens: number;
            /** Cost Cny */
            cost_cny: number;
        };
        /** ValidationError */
        ValidationError: {
            /** Location */
            loc: (string | number)[];
            /** Message */
            msg: string;
            /** Error Type */
            type: string;
            /** Input */
            input?: unknown;
            /** Context */
            ctx?: Record<string, never>;
        };
    };
    responses: never;
    parameters: never;
    requestBodies: never;
    headers: never;
    pathItems: never;
}
export type $defs = Record<string, never>;
export interface operations {
    health_api_v1_health_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HealthOut"];
                };
            };
        };
    };
    translate_api_v1_i18n_translate_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["TranslateIn"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["TranslateOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    auth_status_api_v1_auth_me_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["AuthStatusOut"];
                };
            };
        };
    };
    setup_api_v1_auth_setup_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["AuthSetupIn"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["AuthLoginOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    reset_api_v1_auth_reset_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["AuthResetIn"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["AuthResetOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    login_api_v1_auth_login_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["AuthLoginIn"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["AuthLoginOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_threads_api_v1_threads_get: {
        parameters: {
            query?: {
                /** @description 按标题或 ID 搜索 */
                q?: string | null;
                page?: number;
                page_size?: number;
                /** @description 一次返回全部会话（左栏不再分页）；为 true 时忽略 page/page_size */
                all?: boolean;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ThreadListOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    create_thread_api_v1_threads_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: {
            content: {
                "application/json": components["schemas"]["ThreadCreateIn"] | null;
            };
        };
        responses: {
            /** @description 创建成功 */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    /**
                     * @example {
                     *       "trace_id": "tr_xxx",
                     *       "thread_id": "th_xxx",
                     *       "title": "整理周报",
                     *       "created_at": "2026-10-23T10:00:00+08:00",
                     *       "updated_at": "2026-10-23T10:00:00+08:00",
                     *       "pinned": false,
                     *       "message_count": 0,
                     *       "artifact_count": 0
                     *     }
                     */
                    "application/json": components["schemas"]["ThreadCreateOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_thread_api_v1_threads__thread_id__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                thread_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ThreadDetailEnvelope"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    delete_thread_api_v1_threads__thread_id__delete: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                thread_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            204: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    update_thread_api_v1_threads__thread_id__patch: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                thread_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ThreadUpdateIn"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ThreadCreateOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    reorder_threads_api_v1_threads_reorder_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ThreadReorderIn"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ThreadReorderOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    bulk_delete_threads_api_v1_threads_bulk_delete_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ThreadBulkDeleteIn"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ThreadBulkDeleteOut"];
                };
            };
            /** @description thread_ids 为空或超过 200 个（参数校验失败） */
            400: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_files_api_v1_threads__thread_id__files_get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                thread_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["FileListOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    upload_files_api_v1_threads__thread_id__files_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                thread_id: string;
            };
            cookie?: never;
        };
        requestBody?: {
            content: {
                "multipart/form-data": components["schemas"]["Body_upload_files_api_v1_threads__thread_id__files_post"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["UploadResultOut"];
                };
            };
            /** @description 超过 max_upload_mb 限制 */
            413: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            /** @description 扩展名 / MIME / magic bytes 校验失败 */
            415: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            /** @description 文件解析失败或内容为空 */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
        };
    };
    recognize_file_api_v1_files__file_id__recognize_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                file_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["FileRecognizeOut"];
                };
            };
            /** @description 该素材不需要识别，或已经在识别中 */
            400: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    delete_file_api_v1_files__file_id__delete: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                file_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["DeleteOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    dictation_api_v1_dictation_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "multipart/form-data": components["schemas"]["Body_dictation_api_v1_dictation_post"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["DictationOut"];
                };
            };
            /** @description 音频超过 25MB */
            413: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            /** @description 空音频 / 时长超限 / 解码失败 / 没听清 */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            /** @description 听写被关闭或组件不可用 */
            503: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
        };
    };
    stream_run_api_v1_threads__thread_id__runs_stream_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                thread_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["RunRequestIn"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                    "text/event-stream": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_runs_api_v1_runs_get: {
        parameters: {
            query?: {
                thread_id?: string | null;
                status?: string | null;
                page?: number;
                page_size?: number;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["RunListOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_thread_runs_api_v1_threads__thread_id__runs_get: {
        parameters: {
            query?: {
                page?: number;
                page_size?: number;
            };
            header?: never;
            path: {
                thread_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["RunListOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_run_api_v1_runs__run_id__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                run_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["RunEnvelope"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    cancel_run_api_v1_runs__run_id__cancel_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                run_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["RunCancelOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    retry_run_api_v1_runs__run_id__retry_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                run_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                    "text/event-stream": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_run_events_api_v1_runs__run_id__events_get: {
        parameters: {
            query?: {
                /** @description 只返回 seq > after 的事件 */
                after?: number;
            };
            header?: never;
            path: {
                run_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["RunEventsOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    stream_run_events_api_v1_runs__run_id__events_stream_get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                run_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                    "text/event-stream": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    decide_approval_api_v1_threads__thread_id__approvals__approval_id__post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                thread_id: string;
                approval_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ApprovalRequestIn"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ApprovalDecisionOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_artifacts_api_v1_artifacts_get: {
        parameters: {
            query?: {
                thread_id?: string | null;
                run_id?: string | null;
                /** @description docx | pdf | xlsx | pptx | txt | upload */
                type?: string | null;
                page?: number;
                page_size?: number;
                /** @description 是否把上传的素材也列出来（产物中心默认只列生成的产物） */
                include_uploads?: boolean;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ArtifactListOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_trash_api_v1_artifacts_trash_get: {
        parameters: {
            query?: {
                page?: number;
                page_size?: number;
                /** @description 是否把上传素材也算进来（默认只列生成的产物） */
                include_uploads?: boolean;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ArtifactTrashListOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    restore_artifact_api_v1_artifacts__artifact_id__restore_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                artifact_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    purge_artifact_api_v1_artifacts__artifact_id__purge_delete: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                artifact_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    artifact_open_apps_api_v1_artifacts__artifact_id__open_apps_get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                artifact_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    open_artifact_api_v1_artifacts__artifact_id__open_post: {
        parameters: {
            query?: {
                /** @description 目标程序 id：不传或 system 用系统文件关联；choose 打开系统「打开方式」窗口 */
                app_id?: string | null;
            };
            header?: never;
            path: {
                artifact_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    batch_delete_artifacts_api_v1_artifacts_batch_delete_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ArtifactBatchDeleteIn"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ArtifactBatchDeleteOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_artifact_api_v1_artifacts__artifact_id__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                artifact_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ArtifactEnvelope"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    delete_artifact_api_v1_artifacts__artifact_id__delete: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                artifact_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["DeleteOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    download_artifact_api_v1_artifacts__artifact_id__download_get: {
        parameters: {
            query?: {
                /** @description true 时 Content-Disposition 用 inline：PDF 交给浏览器内置阅读器，不当附件下载 */
                inline?: boolean;
            };
            header?: never;
            path: {
                artifact_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    artifact_thumbnail_api_v1_artifacts__artifact_id__thumbnail_get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                artifact_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description 该产物不是视频 */
            400: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            /** @description 文件或 ffmpeg 不可用 */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    preview_artifact_api_v1_artifacts__artifact_id__preview_get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                artifact_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                    "text/html": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    regenerate_artifact_api_v1_artifacts__artifact_id__regenerate_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                artifact_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                    "text/event-stream": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_settings_api_v1_settings_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["SettingsOut"];
                };
            };
        };
    };
    update_settings_api_v1_settings_put: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["SettingsUpdateIn"];
            };
        };
        responses: {
            /** @description 更新后的生效值 */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    /**
                     * @example {
                     *       "trace_id": "tr_xxx",
                     *       "model_provider": "mock",
                     *       "mock_mode": true,
                     *       "sources": {
                     *         "model_provider": "db",
                     *         "approval_rules": "db"
                     *       }
                     *     }
                     */
                    "application/json": components["schemas"]["SettingsOut"];
                };
            };
            /** @description 不在白名单或类型不合法 */
            400: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_models_api_v1_models_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ModelListOut"];
                };
            };
        };
    };
    upsert_model_api_v1_models_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ModelCreateIn"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ModelEnvelope"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    save_model_key_api_v1_models__model_id__key_put: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                model_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ModelKeyIn"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ModelKeyOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    disconnect_model_key_api_v1_models__model_id__key_delete: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                model_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ModelKeyDisconnectOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    model_balance_api_v1_models__model_id__balance_get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                model_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ModelBalanceOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    test_model_api_v1_models__model_id__test_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                model_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ModelTestOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_templates_api_v1_templates_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["TemplateListOut"];
                };
            };
        };
    };
    create_template_api_v1_templates_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["TemplateCreateIn"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["TemplateEnvelope"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    delete_template_api_v1_templates__template_id__delete: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                template_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            204: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    render_template_api_v1_templates__template_id__render_post: {
        parameters: {
            query: {
                /** @description 目标会话 ID（使用该会话素材） */
                thread_id: string;
            };
            header?: never;
            path: {
                template_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["TemplateRenderOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_skills_api_v1_skills_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["SkillListOut"];
                };
            };
        };
    };
    list_skill_catalog_api_v1_skills_catalog_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["SkillCatalogOut"];
                };
            };
        };
    };
    install_skill_from_catalog_api_v1_skills_catalog__skill_id__install_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                skill_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["SkillInstallOut"];
                };
            };
            /** @description 技能库里没有这个技能 */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            /** @description 已经添加过 */
            409: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    skill_catalog_detail_api_v1_skills_catalog__slug__detail_get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                slug: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["SkillDetailOut"];
                };
            };
            /** @description 技能库里没有这个技能 */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    skill_detail_api_v1_skills__skill_id__detail_get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                skill_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["SkillDetailOut"];
                };
            };
            /** @description 技能不存在 */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    audit_skills_api_v1_skills_audit_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": {
                        [key: string]: unknown;
                    };
                };
            };
        };
    };
    delete_skill_api_v1_skills__skill_id__delete: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                skill_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": {
                        [key: string]: unknown;
                    };
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    patch_skill_api_v1_skills__skill_id__patch: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                skill_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["SkillPatchIn"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["SkillPatchOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    draft_skill_api_v1_skills_draft_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["SkillDraftIn"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["SkillDraftOut"];
                };
            };
            /** @description 没说清楚要什么 */
            400: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    import_skill_api_v1_skills_import_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "multipart/form-data": components["schemas"]["Body_import_skill_api_v1_skills_import_post"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": {
                        [key: string]: unknown;
                    };
                };
            };
            /** @description 文件为空或非 UTF-8 */
            400: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            /** @description 已有同名技能 */
            409: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_skill_trash_api_v1_skills_trash_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": {
                        [key: string]: unknown;
                    };
                };
            };
        };
    };
    restore_skill_trash_api_v1_skills_trash__entry_id__restore_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                entry_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": {
                        [key: string]: unknown;
                    };
                };
            };
            /** @description 回收站里没有该技能 */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            /** @description 同名技能已存在 */
            409: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    purge_skill_trash_api_v1_skills_trash__entry_id__delete: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                entry_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": {
                        [key: string]: unknown;
                    };
                };
            };
            /** @description 回收站里没有该技能 */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    import_skill_from_github_api_v1_skills_github_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["SkillGithubImportIn"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["SkillGithubImportOut"];
                };
            };
            /** @description 仓库地址不合法 */
            400: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            /** @description 仓库里没有 SKILL.md，或没有指定的技能 */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_prompt_packs_api_v1_prompt_packs_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": {
                        [key: string]: unknown;
                    };
                };
            };
        };
    };
    site_icon_api_v1_sites_icon_get: {
        parameters: {
            query: {
                host: string;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    search_api_v1_knowledge_search_get: {
        parameters: {
            query?: {
                q?: string;
                top_k?: number;
                source?: string;
                kind?: string;
                tag?: string;
                collection?: string;
                doc_type?: string;
                lang?: string;
                template?: string;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["KnowledgeSearchOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    stats_api_v1_knowledge_stats_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["KnowledgeStatsOut"];
                };
            };
        };
    };
    cnki_profile_api_v1_knowledge_cnki_profile_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": {
                        [key: string]: unknown;
                    };
                };
            };
        };
    };
    collections_api_v1_knowledge_collections_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["KnowledgeCollectionOut"][];
                };
            };
        };
    };
    documents_api_v1_knowledge_documents_get: {
        parameters: {
            query?: {
                collection?: string;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["KnowledgeDocumentOut"][];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    outline_api_v1_knowledge_outline_get: {
        parameters: {
            query?: {
                source?: string;
                collection?: string;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["KnowledgeOutlineOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    open_chunk_api_v1_knowledge_open__chunk_id__get: {
        parameters: {
            query?: {
                max_chars?: number;
            };
            header?: never;
            path: {
                chunk_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["KnowledgeOpenOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    find_api_v1_knowledge_find_get: {
        parameters: {
            query: {
                pattern: string;
                source?: string;
                limit?: number;
                collection?: string;
                doc_type?: string;
                lang?: string;
                template?: string;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["KnowledgeFindOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    retrieve_api_v1_knowledge_retrieve_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["KnowledgeRetrieveIn"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["KnowledgeRetrieveOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    cite_verify_api_v1_knowledge_cite_verify_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["KnowledgeCiteVerifyIn"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["KnowledgeCiteVerifyOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    review_api_v1_knowledge_review_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["KnowledgeReviewBatchIn"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["KnowledgeReviewOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_projects_api_v1_projects_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": {
                        [key: string]: unknown;
                    };
                };
            };
        };
    };
    create_project_api_v1_projects_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ProjectCreateIn"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": {
                        [key: string]: unknown;
                    };
                };
            };
            /** @description 路径为空 / 不是目录 / 超出项目数量上限 */
            400: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            /** @description 这个文件夹已经在项目列表里 */
            409: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    delete_project_api_v1_projects__project_id__delete: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                project_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": {
                        [key: string]: unknown;
                    };
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    update_project_api_v1_projects__project_id__patch: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                project_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ProjectUpdateIn"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": {
                        [key: string]: unknown;
                    };
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_project_files_api_v1_projects__project_id__files_get: {
        parameters: {
            query?: {
                q?: string | null;
            };
            header?: never;
            path: {
                project_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": {
                        [key: string]: unknown;
                    };
                };
            };
            /** @description 项目不存在或文件夹已被移动 */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    reveal_project_api_v1_projects__project_id__reveal_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                project_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": {
                        [key: string]: unknown;
                    };
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    browse_storage_api_v1_storage_browse_get: {
        parameters: {
            query?: {
                path?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description 当前目录、上级目录、子目录列表与可选起点 */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": {
                        [key: string]: unknown;
                    };
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    make_storage_dir_api_v1_storage_browse_mkdir_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["StorageBrowseMkdirIn"];
            };
        };
        responses: {
            /** @description ok=false + error 表示没建成（重名 / 无权限） */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": {
                        [key: string]: unknown;
                    };
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_storage_paths_api_v1_storage_paths_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": {
                        [key: string]: unknown;
                    };
                };
            };
        };
    };
    set_storage_paths_api_v1_storage_paths_put: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["StorageSetIn"];
            };
        };
        responses: {
            /** @description 返回修改后生效的目录与文件数 */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": {
                        [key: string]: unknown;
                    };
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    reveal_storage_api_v1_storage_reveal_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["StorageRevealIn"];
            };
        };
        responses: {
            /** @description opened=true 表示已唤起文件管理器 */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": {
                        [key: string]: unknown;
                    };
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_desktop_package_api_v1_desktop_package_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description available=false 表示服务端没有安装包，前端退回下载链接 */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["DesktopPackageOut"];
                };
            };
        };
    };
    download_desktop_package_api_v1_desktop_package_download_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["DesktopDownloadIn"];
            };
        };
        responses: {
            /** @description ok=false + error 表示没存成，记录会被清空 */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["DesktopDownloadOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    reveal_desktop_package_api_v1_desktop_package_reveal_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["DesktopActionOut"];
                };
            };
        };
    };
    open_desktop_package_api_v1_desktop_package_open_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["DesktopActionOut"];
                };
            };
        };
    };
    download_info_api_v1_download_desktop_info_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["DownloadInfoOut"];
                };
            };
        };
    };
    download_desktop_api_v1_download_desktop_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description 安装包本体 */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/octet-stream": unknown;
                };
            };
            /** @description 服务端没有可交付的安装包 */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
        };
    };
    save_desktop_api_v1_download_desktop_save_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["SavePackageOut"];
                };
            };
        };
    };
    list_tools_api_v1_tools_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ToolListOut"];
                };
            };
        };
    };
    patch_tool_api_v1_tools__tool_name__patch: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                tool_name: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ToolPatchIn"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ToolPatchOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_subagents_api_v1_subagents_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["SubagentListOut"];
                };
            };
        };
    };
    audit_thread_api_v1_threads__thread_id__audit_get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                thread_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["AuditOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    usage_summary_api_v1_usage_summary_get: {
        parameters: {
            query?: {
                range?: string;
                thread_id?: string | null;
                limit?: number;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["UsageOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    export_audit_api_v1_audit_export_get: {
        parameters: {
            query?: {
                format?: string;
                thread_id?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description 审计导出文件（JSON 或 CSV） */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                    "text/csv": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    submit_feedback_api_v1_feedback_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["FeedbackIn"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["FeedbackOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    enhance_api_v1_prompts_enhance_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["PromptEnhanceIn"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["PromptEnhanceOut"];
                };
            };
            /** @description 没写需求（全是空白） */
            400: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_account_api_v1_account_me_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["AccountProfileOut"];
                };
            };
        };
    };
    rename_account_api_v1_account_profile_patch: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["AccountRenameIn"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["AccountProfileOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    logout_api_v1_account_logout_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["AccountLogoutOut"];
                };
            };
        };
    };
    logout_all_api_v1_account_logout_all_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["AccountLogoutOut"];
                };
            };
        };
    };
    check_update_api_v1_update_check_get: {
        parameters: {
            query?: {
                /** @description 页面当前加载的构建号（assets/index-<hash>.js 里的 hash）；开发态可留空 */
                current_build?: string;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["UpdateCheckOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    run_code_api_v1_code_run_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["RunCodeIn"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["RunCodeOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
}
