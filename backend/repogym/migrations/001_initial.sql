-- Initial schema. The ORM definitions in repogym.models are authoritative.
CREATE TABLE repositories (id VARCHAR PRIMARY KEY, name VARCHAR NOT NULL, source VARCHAR NOT NULL, source_url VARCHAR, root_path VARCHAR NOT NULL, status VARCHAR NOT NULL, error TEXT, technologies JSON NOT NULL, overview JSON NOT NULL, created_at TIMESTAMP NOT NULL, updated_at TIMESTAMP NOT NULL);
CREATE TABLE repository_files (id VARCHAR PRIMARY KEY, repository_id VARCHAR NOT NULL REFERENCES repositories(id) ON DELETE CASCADE, path VARCHAR NOT NULL, language VARCHAR, size INTEGER NOT NULL, UNIQUE(repository_id,path));
CREATE TABLE code_symbols (id VARCHAR PRIMARY KEY, repository_id VARCHAR NOT NULL REFERENCES repositories(id) ON DELETE CASCADE, file_path VARCHAR NOT NULL, name VARCHAR NOT NULL, kind VARCHAR NOT NULL, start_line INTEGER NOT NULL, end_line INTEGER NOT NULL);
CREATE TABLE dependencies (id VARCHAR PRIMARY KEY, repository_id VARCHAR NOT NULL REFERENCES repositories(id) ON DELETE CASCADE, source_path VARCHAR NOT NULL, target VARCHAR NOT NULL, relation VARCHAR NOT NULL, confidence VARCHAR NOT NULL);
CREATE TABLE analysis_jobs (id VARCHAR PRIMARY KEY, repository_id VARCHAR NOT NULL REFERENCES repositories(id) ON DELETE CASCADE, status VARCHAR NOT NULL, stage VARCHAR NOT NULL, error TEXT, created_at TIMESTAMP NOT NULL, updated_at TIMESTAMP NOT NULL);
CREATE INDEX ix_repository_files_repository_id ON repository_files(repository_id);
CREATE INDEX ix_code_symbols_repository_id ON code_symbols(repository_id);
CREATE INDEX ix_dependencies_repository_id ON dependencies(repository_id);
CREATE INDEX ix_analysis_jobs_repository_id ON analysis_jobs(repository_id);
CREATE TABLE file_terms (id VARCHAR PRIMARY KEY, repository_id VARCHAR NOT NULL REFERENCES repositories(id) ON DELETE CASCADE, file_path VARCHAR NOT NULL, term VARCHAR NOT NULL, line_number INTEGER NOT NULL, UNIQUE(repository_id,file_path,term,line_number));
CREATE INDEX ix_file_terms_repository_id ON file_terms(repository_id);
CREATE INDEX ix_file_terms_file_path ON file_terms(file_path);
CREATE INDEX ix_file_terms_term ON file_terms(term);
CREATE TABLE learning_missions (id VARCHAR PRIMARY KEY, repository_id VARCHAR NOT NULL REFERENCES repositories(id) ON DELETE CASCADE, title VARCHAR NOT NULL, objective TEXT NOT NULL, difficulty VARCHAR NOT NULL, tasks JSON NOT NULL, hints JSON NOT NULL, "references" JSON NOT NULL, completion_condition TEXT NOT NULL, completed_tasks JSON NOT NULL, status VARCHAR NOT NULL, created_at TIMESTAMP NOT NULL, updated_at TIMESTAMP NOT NULL);
CREATE INDEX ix_learning_missions_repository_id ON learning_missions(repository_id);
