-- SQLite schema reference generated from SQLAlchemy models.
CREATE TABLE analytics_daily (
	id INTEGER NOT NULL, 
	publication_id INTEGER NOT NULL, 
	metric_date VARCHAR(10) NOT NULL, 
	views INTEGER NOT NULL, 
	watch_seconds FLOAT NOT NULL, 
	likes INTEGER NOT NULL, 
	comments INTEGER NOT NULL, 
	shares INTEGER NOT NULL, 
	followers_gained INTEGER NOT NULL, 
	revenue_vnd FLOAT NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(publication_id) REFERENCES publications (id)
);

CREATE TABLE audit_logs (
	id INTEGER NOT NULL, 
	project_id INTEGER, 
	actor VARCHAR(120) NOT NULL, 
	action VARCHAR(120) NOT NULL, 
	detail TEXT NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(project_id) REFERENCES projects (id)
);

CREATE TABLE channels (
	id INTEGER NOT NULL, 
	name VARCHAR(120) NOT NULL, 
	platform VARCHAR(40) NOT NULL, 
	niche VARCHAR(120) NOT NULL, 
	status VARCHAR(30) NOT NULL, 
	notes TEXT NOT NULL, 
	PRIMARY KEY (id)
);

CREATE TABLE jobs (
	id INTEGER NOT NULL, 
	project_id INTEGER NOT NULL, 
	job_type VARCHAR(50) NOT NULL, 
	status VARCHAR(30) NOT NULL, 
	progress INTEGER NOT NULL, 
	message TEXT NOT NULL, 
	result_path TEXT NOT NULL, 
	error TEXT NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(project_id) REFERENCES projects (id)
);

CREATE TABLE licenses (
	id INTEGER NOT NULL, 
	project_id INTEGER NOT NULL, 
	owner_name VARCHAR(250) NOT NULL, 
	document_path TEXT NOT NULL, 
	verification_status VARCHAR(30) NOT NULL, 
	commercial_use BOOLEAN NOT NULL, 
	translation_allowed BOOLEAN NOT NULL, 
	editing_allowed BOOLEAN NOT NULL, 
	voiceover_allowed BOOLEAN NOT NULL, 
	allowed_platforms TEXT NOT NULL, 
	territories TEXT NOT NULL, 
	start_date VARCHAR(20) NOT NULL, 
	expiry_date VARCHAR(20) NOT NULL, 
	reviewer_notes TEXT NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(project_id) REFERENCES projects (id)
);

CREATE TABLE moderation_reports (
	id INTEGER NOT NULL, 
	project_id INTEGER NOT NULL, 
	score INTEGER NOT NULL, 
	decision VARCHAR(30) NOT NULL, 
	findings_json TEXT NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(project_id) REFERENCES projects (id)
);

CREATE TABLE projects (
	id INTEGER NOT NULL, 
	code VARCHAR(40) NOT NULL, 
	title VARCHAR(250) NOT NULL, 
	workflow_type VARCHAR(30) NOT NULL, 
	description TEXT NOT NULL, 
	status VARCHAR(40) NOT NULL, 
	rights_status VARCHAR(40) NOT NULL, 
	final_human_approval BOOLEAN NOT NULL, 
	asset_rights_confirmed BOOLEAN NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);

CREATE TABLE publications (
	id INTEGER NOT NULL, 
	project_id INTEGER NOT NULL, 
	channel_id INTEGER NOT NULL, 
	status VARCHAR(30) NOT NULL, 
	post_url TEXT NOT NULL, 
	published_at DATETIME, 
	notes TEXT NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(project_id) REFERENCES projects (id), 
	FOREIGN KEY(channel_id) REFERENCES channels (id)
);

CREATE TABLE scripts (
	id INTEGER NOT NULL, 
	project_id INTEGER NOT NULL, 
	version INTEGER NOT NULL, 
	content TEXT NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(project_id) REFERENCES projects (id)
);

CREATE TABLE sources (
	id INTEGER NOT NULL, 
	project_id INTEGER NOT NULL, 
	platform VARCHAR(40) NOT NULL, 
	url TEXT NOT NULL, 
	creator VARCHAR(250) NOT NULL, 
	notes TEXT NOT NULL, 
	local_file TEXT NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(project_id) REFERENCES projects (id)
);
