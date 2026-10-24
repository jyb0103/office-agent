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
    "/api/v1/threads": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** 会话列表（搜索 + 分页，置顶优先） */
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
        /** 产物下载（软删后 404） */
        get: operations["download_artifact_api_v1_artifacts__artifact_id__download_get"];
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
        delete?: never;
        options?: never;
        head?: never;
        /** 启用/停用技能（立即影响运行时提示词与模板 enabled 状态） */
        patch: operations["patch_skill_api_v1_skills__skill_id__patch"];
        trace?: never;
    };
    "/api/v1/tools": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** 已注册工具（含 JSON Schema） */
        get: operations["list_tools_api_v1_tools_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/subagents": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** 已注册子智能体（1 实现 + 2 占位） */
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
}
export type webhooks = Record<string, never>;
export interface components {
    schemas: {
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
             * @description docx | pdf | txt | xlsx | upload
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
             * @description docx | pdf | txt | xlsx | upload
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
            /** Approvals */
            approvals?: {
                [key: string]: unknown;
            }[];
            /** Artifacts */
            artifacts?: {
                [key: string]: unknown;
            }[];
        };
        /** Body_upload_files_api_v1_threads__thread_id__files_post */
        Body_upload_files_api_v1_threads__thread_id__files_post: {
            /** File */
            file?: string | null;
            /** Files */
            files?: string[] | null;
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
             * Text Preview
             * @default
             */
            text_preview: string;
            /** Created At */
            created_at: string;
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
             * @description 当前提交 SHA
             */
            git_sha: string;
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
            /** Engines */
            engines?: string[];
            /** Approval Tools */
            approval_tools?: string[];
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
             * @description 产物格式：docx | pdf | xlsx | md | txt | csv | html；缺省时与首个上传素材同格式，无素材时 docx
             */
            output_format?: string | null;
            /**
             * Run Id
             * @description 断线续传：配合 Last-Event-ID / after 回放该运行事件
             */
            run_id?: string | null;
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
            /** Mail To */
            mail_to: string;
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
            /** Mail To */
            mail_to?: string | null;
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
            /** Description */
            description: string;
            /** Triggers */
            triggers?: string[];
            /** Enabled */
            enabled: boolean;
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
             * Text Preview
             * @description 解析文本前 200 字预览
             * @default
             */
            text_preview: string;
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
             * Text Preview
             * @description 解析文本前 200 字预览
             * @default
             */
            text_preview: string;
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
            /** Tokens */
            tokens: number;
            /** Cost Cny */
            cost_cny: number;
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
    list_threads_api_v1_threads_get: {
        parameters: {
            query?: {
                /** @description 按标题或 ID 搜索 */
                q?: string | null;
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
                /** @description docx | pdf | txt | xlsx | upload */
                type?: string | null;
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
}
