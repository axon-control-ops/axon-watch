CREATE TABLE runs (
            run_id TEXT PRIMARY KEY,
            workspace_id TEXT NOT NULL,
            lane_id TEXT NOT NULL,
            mode TEXT NOT NULL,
            status TEXT NOT NULL,
            phase TEXT NOT NULL,
            summary TEXT NOT NULL,
            detail TEXT NOT NULL,
            started_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            ended_at TEXT,
            can_stop INTEGER NOT NULL,
            can_resume INTEGER NOT NULL,
            can_approve INTEGER NOT NULL,
            can_review INTEGER NOT NULL,
            current_step TEXT,
            history_ref TEXT NOT NULL
        , employee_role TEXT, task_id TEXT, dismiss_reason TEXT NOT NULL DEFAULT '');
CREATE TABLE chat_threads (
            thread_id TEXT PRIMARY KEY,
            workspace_id TEXT NOT NULL,
            run_id TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        , thread_kind TEXT NOT NULL DEFAULT 'operator', title TEXT, employee_id TEXT, employee_role TEXT, archived_at TEXT);
CREATE TABLE chat_messages (
            message_id TEXT PRIMARY KEY,
            thread_id TEXT NOT NULL,
            workspace_id TEXT NOT NULL,
            run_id TEXT,
            role TEXT NOT NULL,
            content TEXT NOT NULL,
            created_at TEXT NOT NULL, speaker_name TEXT, speaker_role TEXT, speaker_employee_id TEXT,
            FOREIGN KEY(thread_id) REFERENCES chat_threads(thread_id)
        );
CREATE TABLE run_history (
            history_ref TEXT NOT NULL,
            sequence INTEGER NOT NULL,
            transition_json TEXT NOT NULL,
            PRIMARY KEY(history_ref, sequence)
        );
CREATE TABLE workspace_handoffs (
            handoff_id TEXT PRIMARY KEY,
            source_workspace_id TEXT NOT NULL,
            target_workspace_id TEXT NOT NULL,
            task TEXT NOT NULL,
            reason TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'recorded',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        , target_task_id TEXT, routed_role TEXT NOT NULL DEFAULT '', routed_employee_id TEXT NOT NULL DEFAULT '', communication_thread_id TEXT, source_communication_thread_id TEXT, mission_id TEXT);
CREATE TABLE operator_presence_settings (
            settings_key TEXT PRIMARY KEY,
            settings_json TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
CREATE INDEX idx_runs_updated_at
            ON runs(updated_at DESC, run_id ASC);
CREATE INDEX idx_runs_phase
            ON runs(phase);
CREATE INDEX idx_chat_threads_workspace
            ON chat_threads(workspace_id, updated_at DESC);
CREATE INDEX idx_chat_messages_thread
            ON chat_messages(thread_id, created_at ASC, message_id ASC);
CREATE INDEX idx_workspace_handoffs_source
            ON workspace_handoffs(source_workspace_id, created_at DESC);
CREATE INDEX idx_workspace_handoffs_target
            ON workspace_handoffs(target_workspace_id, created_at DESC);
CREATE INDEX idx_chat_threads_workspace_kind
            ON chat_threads(workspace_id, thread_kind, updated_at DESC)
        ;
CREATE TABLE research_cache (
            cache_key TEXT PRIMARY KEY,
            kind TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            expires_at TEXT NOT NULL
        );
CREATE TABLE chat_attachments (
            attachment_id TEXT PRIMARY KEY,
            workspace_id TEXT NOT NULL,
            message_id TEXT,
            thread_id TEXT,
            filename TEXT NOT NULL,
            mime_type TEXT NOT NULL,
            storage_path TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
CREATE INDEX idx_chat_attachments_message
            ON chat_attachments(message_id, created_at ASC)
        ;
CREATE INDEX idx_chat_attachments_workspace
            ON chat_attachments(workspace_id, created_at DESC)
        ;
CREATE TABLE kairo_voice_log (
            entry_id TEXT PRIMARY KEY,
            created_at TEXT NOT NULL,
            session_id TEXT NOT NULL,
            workspace_id TEXT,
            raw_content TEXT NOT NULL,
            normalized_content TEXT NOT NULL,
            reply TEXT NOT NULL,
            turn_kind TEXT NOT NULL,
            source TEXT NOT NULL,
            stt_note TEXT
        , duration_ms INTEGER, runtime_dispatched INTEGER NOT NULL DEFAULT 0, dispatch_lane TEXT, action_tier TEXT, voice_routing_mode TEXT, model_receipt_json TEXT, submission_intent TEXT);
CREATE INDEX idx_kairo_voice_log_created
            ON kairo_voice_log(created_at DESC);
CREATE TABLE operator_memories (
            memory_id TEXT PRIMARY KEY,
            workspace_id TEXT NOT NULL,
            scope TEXT NOT NULL,
            kind TEXT NOT NULL,
            title TEXT NOT NULL,
            content TEXT NOT NULL,
            source_refs_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        , due_at TEXT NOT NULL DEFAULT '', snoozed_until TEXT NOT NULL DEFAULT '', trigger TEXT NOT NULL DEFAULT '', priority TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT '', last_presented_at TEXT NOT NULL DEFAULT '', dismiss_reason TEXT NOT NULL DEFAULT '');
CREATE INDEX idx_operator_memories_workspace
            ON operator_memories(workspace_id, updated_at DESC);
CREATE INDEX idx_operator_memories_kind
            ON operator_memories(kind, updated_at DESC);
CREATE TABLE kairo_session_memory (
            session_key TEXT PRIMARY KEY,
            turns_json TEXT NOT NULL,
            entities_json TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
CREATE INDEX idx_kairo_session_memory_updated
            ON kairo_session_memory(updated_at DESC);
CREATE TABLE email_operator_settings (
            settings_key TEXT PRIMARY KEY,
            settings_json TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
CREATE TABLE safe_improvement_traces (
            trace_id TEXT PRIMARY KEY,
            created_at TEXT NOT NULL,
            workspace_id TEXT NOT NULL,
            source_kind TEXT NOT NULL,
            source_ref TEXT NOT NULL,
            summary TEXT NOT NULL,
            receipt_refs_json TEXT NOT NULL,
            redacted_payload_json TEXT NOT NULL
        );
CREATE TABLE safe_improvement_cases (
            case_id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            metric TEXT NOT NULL,
            threshold REAL NOT NULL,
            comparator TEXT NOT NULL,
            baseline_value REAL
        );
CREATE TABLE safe_improvement_proposals (
            proposal_id TEXT PRIMARY KEY,
            created_at TEXT NOT NULL,
            workspace_id TEXT NOT NULL,
            trace_id TEXT NOT NULL,
            case_id TEXT NOT NULL,
            status TEXT NOT NULL,
            effect_kind TEXT NOT NULL,
            title TEXT NOT NULL,
            isolation_root TEXT,
            baseline_commit TEXT,
            baseline_marker TEXT,
            candidate_marker TEXT,
            verification_json TEXT,
            effect_fingerprint TEXT,
            approval_json TEXT,
            receipts_json TEXT NOT NULL,
            error TEXT
        );
CREATE INDEX idx_safe_improvement_proposals_created
            ON safe_improvement_proposals(created_at DESC);
CREATE INDEX idx_runs_employee_role
            ON runs(workspace_id, employee_role)
        ;
CREATE TABLE worker_scheduler_settings (
            settings_key TEXT PRIMARY KEY,
            settings_json TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
CREATE INDEX idx_chat_threads_employee
                ON chat_threads(workspace_id, thread_kind, employee_id)
            ;
CREATE INDEX idx_chat_threads_archived
            ON chat_threads(workspace_id, thread_kind, archived_at, updated_at DESC)
        ;
CREATE INDEX idx_operator_memories_due
                ON operator_memories(status, due_at)
            ;
CREATE TABLE host_devices (
            device_id TEXT PRIMARY KEY,
            hostname TEXT NOT NULL,
            platform TEXT NOT NULL,
            last_seen_at TEXT NOT NULL,
            capabilities_json TEXT NOT NULL,
            status TEXT NOT NULL
        );
CREATE TABLE host_snapshots (
            snapshot_id TEXT PRIMARY KEY,
            device_id TEXT NOT NULL,
            generated_at TEXT NOT NULL,
            payload_json TEXT NOT NULL
        );
CREATE INDEX idx_host_snapshots_device
            ON host_snapshots(device_id, generated_at DESC);
CREATE TABLE host_events (
            event_id TEXT PRIMARY KEY,
            device_id TEXT NOT NULL,
            kind TEXT NOT NULL,
            title TEXT NOT NULL,
            detail TEXT NOT NULL,
            occurred_at TEXT NOT NULL,
            artifact_id TEXT NOT NULL,
            sensitivity TEXT NOT NULL,
            meta_json TEXT NOT NULL
        );
CREATE INDEX idx_host_events_device
            ON host_events(device_id, occurred_at DESC);
CREATE TABLE host_artifacts (
            artifact_id TEXT PRIMARY KEY,
            device_id TEXT NOT NULL,
            path TEXT NOT NULL,
            title TEXT NOT NULL,
            kind TEXT NOT NULL,
            mime_type TEXT NOT NULL,
            origin TEXT NOT NULL,
            sensitivity TEXT NOT NULL,
            modified_at TEXT NOT NULL,
            size_bytes INTEGER NOT NULL,
            thumbnail_local INTEGER NOT NULL,
            workspace_id TEXT NOT NULL,
            meta_json TEXT NOT NULL
        );
CREATE INDEX idx_host_artifacts_modified
            ON host_artifacts(device_id, modified_at DESC);
CREATE TABLE host_action_receipts (
            receipt_id TEXT PRIMARY KEY,
            device_id TEXT NOT NULL,
            command_id TEXT NOT NULL,
            action TEXT NOT NULL,
            tier TEXT NOT NULL,
            status TEXT NOT NULL,
            result_summary TEXT NOT NULL,
            created_at TEXT NOT NULL,
            meta_json TEXT NOT NULL
        );
CREATE INDEX idx_host_receipts_command
            ON host_action_receipts(command_id, created_at DESC);
CREATE TABLE host_policy (
            policy_key TEXT PRIMARY KEY,
            policy_json TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
CREATE INDEX idx_runs_task_id
            ON runs(task_id)
        ;
CREATE TABLE workspace_tasks (
            task_id TEXT PRIMARY KEY,
            workspace_id TEXT NOT NULL,
            goal TEXT NOT NULL,
            acceptance_criteria TEXT NOT NULL DEFAULT '',
            risk TEXT NOT NULL DEFAULT 'normal',
            owner_role TEXT NOT NULL DEFAULT '',
            dependencies_json TEXT NOT NULL DEFAULT '[]',
            status TEXT NOT NULL,
            lease_holder TEXT,
            lease_expires_at TEXT,
            attempt_budget INTEGER NOT NULL DEFAULT 3,
            attempts_used INTEGER NOT NULL DEFAULT 0,
            terminal_outcome TEXT,
            run_id TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        , exclusive_paths_json TEXT NOT NULL DEFAULT '[]', assignee_name TEXT NOT NULL DEFAULT '', attachment_ids_json TEXT NOT NULL DEFAULT '[]', source_message_id TEXT NOT NULL DEFAULT '', output_artifacts_json TEXT NOT NULL DEFAULT '[]', allowed_paths_json TEXT NOT NULL DEFAULT '[]', approval_receipt_id TEXT, mission_id TEXT);
CREATE INDEX idx_workspace_tasks_workspace_status
            ON workspace_tasks(workspace_id, status, updated_at DESC)
        ;
CREATE INDEX idx_workspace_tasks_lease
            ON workspace_tasks(status, lease_expires_at)
        ;
CREATE TABLE lead_plans (
            plan_id TEXT PRIMARY KEY,
            workspace_id TEXT NOT NULL,
            goal TEXT NOT NULL,
            mode TEXT NOT NULL,
            status TEXT NOT NULL,
            plan_json TEXT NOT NULL,
            supersedes_plan_id TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
CREATE INDEX idx_lead_plans_workspace_status
            ON lead_plans(workspace_id, status, updated_at DESC);
CREATE TABLE lead_plan_tasks (
            plan_id TEXT NOT NULL,
            plan_key TEXT NOT NULL,
            task_id TEXT NOT NULL,
            PRIMARY KEY(plan_id, plan_key)
        );
CREATE TABLE lead_plan_receipts (
            receipt_id TEXT PRIMARY KEY,
            plan_id TEXT NOT NULL,
            workspace_id TEXT NOT NULL,
            kind TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
CREATE INDEX idx_lead_plan_receipts_plan
            ON lead_plan_receipts(plan_id, created_at ASC);
CREATE INDEX idx_lead_plan_tasks_task
            ON lead_plan_tasks(task_id);
CREATE TABLE lead_adhoc_receipts (
            receipt_id TEXT PRIMARY KEY,
            workspace_id TEXT NOT NULL,
            run_id TEXT NOT NULL,
            kind TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
CREATE INDEX idx_lead_adhoc_receipts_workspace
            ON lead_adhoc_receipts(workspace_id, created_at DESC);
CREATE INDEX idx_lead_adhoc_receipts_run_kind
            ON lead_adhoc_receipts(run_id, kind);
CREATE TABLE workspace_composer_prefs (
            workspace_id TEXT PRIMARY KEY,
            cursor_cli_model TEXT NOT NULL,
            updated_at TEXT NOT NULL
        , runtime_target TEXT, auto_allowed_runtimes_json TEXT, max_concurrent_runtimes INTEGER, claude_cli_model TEXT, codex_cli_model TEXT);
CREATE TABLE autonomy_attention_receipts (
            receipt_id TEXT PRIMARY KEY,
            workspace_id TEXT NOT NULL DEFAULT '',
            kind TEXT NOT NULL,
            decision TEXT NOT NULL,
            tier TEXT NOT NULL,
            risk TEXT NOT NULL DEFAULT 'normal',
            title TEXT NOT NULL DEFAULT '',
            detail TEXT NOT NULL DEFAULT '',
            dedupe_key TEXT NOT NULL DEFAULT '',
            task_id TEXT,
            ask_operator INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'recorded',
            resolution TEXT NOT NULL DEFAULT '',
            resolved_at TEXT,
            payload_json TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL
        );
CREATE INDEX idx_autonomy_receipts_created
            ON autonomy_attention_receipts(created_at DESC)
        ;
CREATE INDEX idx_autonomy_receipts_dedupe
            ON autonomy_attention_receipts(dedupe_key, created_at DESC)
        ;
CREATE TABLE autonomy_attention_meta (
            meta_key TEXT PRIMARY KEY,
            meta_value TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
CREATE TABLE evidence_registry (
            evidence_id TEXT PRIMARY KEY,
            source_table TEXT NOT NULL,
            source_id TEXT NOT NULL,
            source_ref_json TEXT NOT NULL DEFAULT '{}',
            kind TEXT NOT NULL DEFAULT '',
            summary TEXT NOT NULL DEFAULT '',
            workspace_id TEXT NOT NULL DEFAULT '',
            run_id TEXT,
            task_id TEXT,
            mission_id TEXT,
            decision_id TEXT,
            tags_json TEXT NOT NULL DEFAULT '[]',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
CREATE UNIQUE INDEX idx_evidence_registry_source
            ON evidence_registry(source_table, source_id);
CREATE INDEX idx_evidence_registry_mission
            ON evidence_registry(mission_id, created_at DESC);
CREATE INDEX idx_evidence_registry_run
            ON evidence_registry(run_id, created_at DESC);
CREATE INDEX idx_evidence_registry_task
            ON evidence_registry(task_id, created_at DESC);
CREATE TABLE mission_registry (
            mission_id TEXT PRIMARY KEY,
            workspace_id TEXT NOT NULL DEFAULT '',
            title TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'active',
            risk TEXT NOT NULL DEFAULT 'normal',
            lead_plan_id TEXT,
            success_criteria_json TEXT NOT NULL DEFAULT '[]',
            checkpoint_json TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
CREATE INDEX idx_mission_registry_workspace_status
            ON mission_registry(workspace_id, status, updated_at DESC);
CREATE INDEX idx_mission_registry_lead_plan
            ON mission_registry(lead_plan_id);
CREATE TABLE decision_registry (
            decision_id TEXT PRIMARY KEY,
            actor TEXT NOT NULL,
            capability_id TEXT NOT NULL DEFAULT '',
            decision TEXT NOT NULL,
            tier TEXT NOT NULL DEFAULT '',
            risk TEXT NOT NULL DEFAULT 'normal',
            explanation TEXT NOT NULL DEFAULT '',
            confidence REAL,
            confidence_note TEXT NOT NULL DEFAULT '',
            mission_id TEXT,
            task_id TEXT,
            run_id TEXT,
            source_table TEXT NOT NULL DEFAULT '',
            source_id TEXT NOT NULL DEFAULT '',
            evidence_ids_json TEXT NOT NULL DEFAULT '[]',
            status TEXT NOT NULL DEFAULT 'recorded',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            resolved_at TEXT
        );
CREATE INDEX idx_decision_registry_mission
            ON decision_registry(mission_id, created_at DESC);
CREATE INDEX idx_decision_registry_task
            ON decision_registry(task_id, created_at DESC);
CREATE INDEX idx_decision_registry_run
            ON decision_registry(run_id, created_at DESC);
CREATE TABLE capability_registry (
            capability_id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'active',
            owner_role TEXT NOT NULL DEFAULT '',
            route_paths_json TEXT NOT NULL DEFAULT '[]',
            adr_ids_json TEXT NOT NULL DEFAULT '[]',
            success_criteria_json TEXT NOT NULL DEFAULT '[]',
            version TEXT NOT NULL DEFAULT '0.1.0',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
CREATE UNIQUE INDEX idx_capability_registry_name
            ON capability_registry(name);
CREATE TABLE adr_registry (
            adr_id TEXT PRIMARY KEY,
            number INTEGER NOT NULL,
            title TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'proposed',
            doc_path TEXT NOT NULL DEFAULT '',
            summary TEXT NOT NULL DEFAULT '',
            capability_ids_json TEXT NOT NULL DEFAULT '[]',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
CREATE UNIQUE INDEX idx_adr_registry_number
            ON adr_registry(number);
CREATE TABLE technical_debt_registry (
            debt_id TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            severity TEXT NOT NULL DEFAULT 'low',
            area TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'open',
            evidence_ids_json TEXT NOT NULL DEFAULT '[]',
            adr_id TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
CREATE INDEX idx_technical_debt_registry_status
            ON technical_debt_registry(status, severity, updated_at DESC);
CREATE TABLE platform_health_registry (
            snapshot_id TEXT PRIMARY KEY,
            scope TEXT NOT NULL DEFAULT 'platform',
            status TEXT NOT NULL DEFAULT 'unknown',
            signals_json TEXT NOT NULL DEFAULT '{}',
            source TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
CREATE INDEX idx_platform_health_registry_scope
            ON platform_health_registry(scope, created_at DESC);
CREATE TABLE workspace_composer_sandboxes (
            workspace_id TEXT PRIMARY KEY,
            manual_enabled INTEGER NOT NULL DEFAULT 0,
            checkout_id TEXT,
            checkout_root TEXT,
            retained_reason TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
CREATE TABLE workspace_missions (
            mission_id TEXT PRIMARY KEY,
            dedupe_key TEXT NOT NULL UNIQUE,
            goal TEXT NOT NULL,
            status TEXT NOT NULL,
            risk TEXT NOT NULL DEFAULT 'normal',
            source_workspace_id TEXT NOT NULL,
            source_task_id TEXT,
            source_run_id TEXT,
            impact_json TEXT NOT NULL DEFAULT '[]',
            blocker TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        , integration_manifest_json TEXT NOT NULL DEFAULT '{}', promotions_json TEXT NOT NULL DEFAULT '[]', blocker_code TEXT NOT NULL DEFAULT '');
CREATE TABLE workspace_mission_nodes (
            node_id TEXT PRIMARY KEY,
            mission_id TEXT NOT NULL,
            workspace_id TEXT NOT NULL,
            task_id TEXT,
            owner_role TEXT NOT NULL DEFAULT '',
            relation TEXT NOT NULL DEFAULT 'affected',
            status TEXT NOT NULL DEFAULT 'planned',
            dependency_task_ids_json TEXT NOT NULL DEFAULT '[]',
            delivery_id TEXT,
            commit_sha TEXT,
            draft_pr_url TEXT,
            delivery_stage TEXT,
            verification_json TEXT NOT NULL DEFAULT '{}',
            blocker TEXT NOT NULL DEFAULT '',
            promotion_order INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            UNIQUE(mission_id, workspace_id),
            FOREIGN KEY(mission_id) REFERENCES workspace_missions(mission_id)
        );
CREATE INDEX idx_workspace_missions_status
            ON workspace_missions(status, updated_at DESC);
CREATE INDEX idx_workspace_mission_nodes_workspace
            ON workspace_mission_nodes(workspace_id, status, updated_at DESC);
CREATE INDEX idx_runs_employee_dismiss
            ON runs(workspace_id, employee_role, dismiss_reason)
        ;
CREATE TABLE bridge_agent_instances (
          agent_instance_id TEXT PRIMARY KEY, workspace_id TEXT NOT NULL,
          provider TEXT NOT NULL, connection_class TEXT NOT NULL, run_id TEXT,
          state TEXT NOT NULL, last_seen_at TEXT, created_at TEXT NOT NULL
        , is_slot INTEGER NOT NULL DEFAULT 0);
CREATE INDEX idx_bridge_agents_workspace ON bridge_agent_instances(workspace_id, created_at DESC);
CREATE TABLE bridge_conversations (
          conversation_id TEXT PRIMARY KEY, workspace_id TEXT NOT NULL, chat_thread_id TEXT,
          created_at TEXT NOT NULL
        );
CREATE TABLE bridge_messages (
          message_id TEXT PRIMARY KEY, workspace_id TEXT NOT NULL, conversation_id TEXT NOT NULL,
          sender_principal TEXT NOT NULL, body TEXT NOT NULL, causation_id TEXT,
          idempotency_key TEXT NOT NULL, created_at TEXT NOT NULL, sender_provider TEXT, sender_agent_instance_id TEXT, target_provider TEXT, target_agent_instance_id TEXT, about_path TEXT,
          UNIQUE(workspace_id, idempotency_key)
        );
CREATE TABLE bridge_deliveries (
          delivery_id TEXT PRIMARY KEY, workspace_id TEXT NOT NULL, message_id TEXT NOT NULL,
          agent_instance_id TEXT NOT NULL, status TEXT NOT NULL, attempt_count INTEGER NOT NULL DEFAULT 0,
          provider_receipt_id TEXT, error_class TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL, response_content TEXT, lease_token TEXT, lease_expires_at TEXT,
          UNIQUE(workspace_id, message_id, agent_instance_id),
          FOREIGN KEY(message_id) REFERENCES bridge_messages(message_id),
          FOREIGN KEY(agent_instance_id) REFERENCES bridge_agent_instances(agent_instance_id)
        );
CREATE INDEX idx_bridge_deliveries_workspace ON bridge_deliveries(workspace_id, updated_at DESC);
CREATE TABLE bridge_events (
          workspace_id TEXT NOT NULL, sequence INTEGER NOT NULL, event_id TEXT NOT NULL,
          event_type TEXT NOT NULL, actor TEXT NOT NULL, causation_id TEXT, metadata_json TEXT NOT NULL,
          created_at TEXT NOT NULL, PRIMARY KEY(workspace_id, sequence), UNIQUE(event_id)
        );
CREATE TABLE bridge_task_links (
          link_id TEXT PRIMARY KEY, workspace_id TEXT NOT NULL, task_id TEXT NOT NULL,
          delivery_id TEXT NOT NULL, acknowledgement_receipt_id TEXT, created_at TEXT NOT NULL,
          UNIQUE(workspace_id, task_id, delivery_id)
        );
CREATE TABLE bridge_path_touches (
          touch_id TEXT PRIMARY KEY, workspace_id TEXT NOT NULL, path TEXT NOT NULL,
          agent_instance_id TEXT NOT NULL, provider TEXT NOT NULL, kind TEXT NOT NULL,
          message_id TEXT, run_id TEXT, task_id TEXT, created_at TEXT NOT NULL
        );
CREATE INDEX idx_bridge_touches_workspace_path
          ON bridge_path_touches(workspace_id, path, created_at DESC);
