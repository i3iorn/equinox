-- Equinox schema reference - GENERATED FILE, DO NOT EDIT.
--
-- The authoritative schema is the cumulative result of the migrations in
-- src/equinox/storage/migrations.py (Database.__init__ runs them). This
-- file mirrors that end state for humans and tooling:
--
--   regenerate : python scripts/generate_schema_reference.py
--   verify     : python scripts/generate_schema_reference.py --check
--   enforced by: tests/storage/test_schema_reference_sync.py
--
-- Baseline version: v25 (see MIGRATIONS).


-- collection_folders
CREATE TABLE collection_folders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    collection_id INTEGER NOT NULL REFERENCES collections(id) ON DELETE CASCADE,
    path TEXT NOT NULL,
    description TEXT DEFAULT '',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    auth_type TEXT,
    auth_data TEXT,
    UNIQUE(collection_id, path)
);

-- collection_variable_groups
CREATE TABLE collection_variable_groups (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    collection_id INTEGER NOT NULL,
    group_id INTEGER NOT NULL,
    priority INTEGER DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (collection_id) REFERENCES collections(id) ON DELETE CASCADE,
    FOREIGN KEY (group_id) REFERENCES variable_groups(id) ON DELETE CASCADE,
    UNIQUE(collection_id, group_id)
);

-- collection_variables
CREATE TABLE collection_variables (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    collection_id INTEGER NOT NULL,
    key TEXT NOT NULL,
    value TEXT NOT NULL,
    description TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (collection_id) REFERENCES collections(id) ON DELETE CASCADE,
    UNIQUE(collection_id, key)
);

-- collections
CREATE TABLE collections (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    description TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    auth_type TEXT,
    auth_data TEXT
);

-- cookies
CREATE TABLE cookies (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    value TEXT NOT NULL DEFAULT '',
    domain TEXT NOT NULL DEFAULT '',
    path TEXT NOT NULL DEFAULT '/',
    secure INTEGER DEFAULT 0,
    http_only INTEGER DEFAULT 0,
    expires TIMESTAMP,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(name, domain, path)
);

-- endpoint_stats
CREATE TABLE endpoint_stats (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    url_pattern TEXT NOT NULL,
    method TEXT NOT NULL,
    call_count INTEGER DEFAULT 0,
    total_elapsed REAL DEFAULT 0,
    min_elapsed REAL,
    max_elapsed REAL,
    elapsed_values TEXT DEFAULT '[]',
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- environments
CREATE TABLE environments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    description TEXT,
    variables TEXT NOT NULL,
    is_active INTEGER DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    secret_keys TEXT DEFAULT '[]'
);

-- global_variables
CREATE TABLE global_variables (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    key TEXT NOT NULL UNIQUE,
    value TEXT NOT NULL,
    description TEXT DEFAULT '',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- history
CREATE TABLE history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    request_id INTEGER,
    method TEXT NOT NULL,
    url TEXT NOT NULL,
    status_code INTEGER,
    reason TEXT,
    request_headers TEXT,
    request_body TEXT,
    response_headers TEXT,
    response_body BLOB,
    elapsed REAL,
    error TEXT,
    executed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    response_size INTEGER,
    environment_id INTEGER REFERENCES environments(id) ON DELETE SET NULL,
    request_correlation_id TEXT,
    FOREIGN KEY (request_id) REFERENCES requests(id) ON DELETE SET NULL
);

-- history_index
CREATE TABLE history_index (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    history_id INTEGER UNIQUE NOT NULL,
    method TEXT NOT NULL,
    normalized_url TEXT NOT NULL,
    path_segments TEXT NOT NULL,
    query_params TEXT NOT NULL,
    body_hash TEXT,
    response_success INTEGER NOT NULL DEFAULT 0,
    executed_at TEXT,
    FOREIGN KEY(history_id) REFERENCES history(id) ON DELETE CASCADE
);

-- oauth_clients
CREATE TABLE oauth_clients (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    token_url TEXT NOT NULL,
    client_id TEXT NOT NULL,
    client_secret TEXT NOT NULL DEFAULT '',
    scope TEXT DEFAULT '',
    grant_type TEXT NOT NULL DEFAULT 'client_credentials',
    extra_params TEXT DEFAULT '{}',
    description TEXT DEFAULT '',
    is_default INTEGER DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    token_auth TEXT DEFAULT 'body',
    verify_ssl INTEGER DEFAULT 1
);

-- requests
CREATE TABLE requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    collection_id INTEGER,
    name TEXT NOT NULL,
    description TEXT,
    method TEXT NOT NULL,
    url TEXT NOT NULL,
    headers TEXT,
    params TEXT,
    body TEXT,
    auth_type TEXT,
    auth_data TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    tags TEXT DEFAULT '',
    folder TEXT DEFAULT '',
    timeout REAL DEFAULT 30.0,
    verify_ssl INTEGER DEFAULT 1,
    follow_redirects INTEGER DEFAULT 1,
    captures TEXT DEFAULT '[]',
    pre_script TEXT DEFAULT '',
    post_script TEXT DEFAULT '',
    cert_path TEXT,
    cert_key_path TEXT,
    sort_order INTEGER DEFAULT 0,
    assertions TEXT DEFAULT '[]',
    path_params TEXT DEFAULT '{}',
    FOREIGN KEY (collection_id) REFERENCES collections(id) ON DELETE CASCADE
);

-- response_schemas
CREATE TABLE response_schemas (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    url_pattern TEXT NOT NULL,
    method TEXT NOT NULL,
    schema_hash TEXT NOT NULL,
    schema_json TEXT NOT NULL,
    captured_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- saved_credentials
CREATE TABLE saved_credentials (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    auth_type TEXT NOT NULL,
    config TEXT NOT NULL DEFAULT '{}',
    description TEXT DEFAULT '',
    is_default INTEGER DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- schema_version
CREATE TABLE schema_version (
    version INTEGER PRIMARY KEY,
    description TEXT NOT NULL,
    applied_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- variable_group_items
CREATE TABLE variable_group_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    group_id INTEGER NOT NULL,
    key TEXT NOT NULL,
    value TEXT NOT NULL,
    description TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (group_id) REFERENCES variable_groups(id) ON DELETE CASCADE,
    UNIQUE(group_id, key)
);

-- variable_groups
CREATE TABLE variable_groups (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    description TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- indexes
-- idx_collection_folders_collection
CREATE INDEX idx_collection_folders_collection
    ON collection_folders(collection_id);

-- idx_collection_variable_groups_collection
CREATE INDEX idx_collection_variable_groups_collection ON collection_variable_groups(collection_id);

-- idx_collection_variable_groups_group
CREATE INDEX idx_collection_variable_groups_group ON collection_variable_groups(group_id);

-- idx_collection_variables_collection
CREATE INDEX idx_collection_variables_collection ON collection_variables(collection_id);

-- idx_endpoint_stats_pattern
CREATE UNIQUE INDEX idx_endpoint_stats_pattern
    ON endpoint_stats(url_pattern, method);

-- idx_environments_active
CREATE INDEX idx_environments_active ON environments(is_active);

-- idx_history_executed_at
CREATE INDEX idx_history_executed_at ON history(executed_at DESC);

-- idx_history_index_method_norm
CREATE INDEX idx_history_index_method_norm ON history_index(method, normalized_url);

-- idx_history_index_method_norm_executed
CREATE INDEX idx_history_index_method_norm_executed
    ON history_index(method, normalized_url, executed_at DESC);

-- idx_history_index_success_method_norm_executed
CREATE INDEX idx_history_index_success_method_norm_executed
    ON history_index(response_success, method, normalized_url, executed_at DESC);

-- idx_history_method
CREATE INDEX idx_history_method ON history(method);

-- idx_history_request_correlation_id
CREATE INDEX idx_history_request_correlation_id
    ON history(request_correlation_id);

-- idx_history_status_code
CREATE INDEX idx_history_status_code ON history(status_code);

-- idx_history_url
CREATE INDEX idx_history_url ON history(url);

-- idx_oauth_clients_default
CREATE INDEX idx_oauth_clients_default ON oauth_clients(is_default);

-- idx_requests_collection
CREATE INDEX idx_requests_collection ON requests(collection_id);

-- idx_response_schemas_pattern
CREATE UNIQUE INDEX idx_response_schemas_pattern
    ON response_schemas(url_pattern, method);

-- idx_saved_creds_default
CREATE INDEX idx_saved_creds_default ON saved_credentials(is_default);

-- idx_saved_creds_type
CREATE INDEX idx_saved_creds_type    ON saved_credentials(auth_type);

-- idx_variable_group_items_group
CREATE INDEX idx_variable_group_items_group ON variable_group_items(group_id);
