export const AGENT_LABEL = {
  incident_analysis: 'Agent 1 · Incident Analysis',
  memory_learning: 'Agent 2 · Memory & Learning',
  solution_recommendation: 'Agent 3 · Recommendation',
  validation_safety: 'Agent 4 · Validation & Safety',
}

export const WORKFLOW = [
  'RECEIVED', 'ANALYZING', 'MEMORY_RETRIEVAL', 'RECOMMENDING', 'VALIDATING', 'AWAITING_APPROVAL',
  'EXECUTING_SIMULATION', 'VERIFYING', 'RESOLVED',
]

export const ACTION_KEYS = [
  'increase_db_pool', 'restart_app_service', 'kill_long_running_queries', 'enable_circuit_breaker',
  'scale_out_service', 'failover_network_route', 'rotate_auth_credentials', 'rollback_deployment',
  'collect_diagnostics',
]

export const ROOT_CAUSES = {
  db_connection_pool_exhaustion: 'Database connection pool exhaustion',
  slow_database_queries: 'Slow or blocking database queries',
  upstream_api_timeout: 'Upstream dependency timeout',
  memory_leak: 'Memory leak / heap exhaustion',
  cpu_saturation: 'CPU saturation',
  network_connectivity_failure: 'Network connectivity failure',
  auth_token_expiry: 'Expired or invalid authentication credentials',
  application_bug_deploy: 'Application defect introduced by a deployment',
}
