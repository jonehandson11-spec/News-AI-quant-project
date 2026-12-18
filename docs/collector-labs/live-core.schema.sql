-- Selected core table definitions from stream.sqlite3. No rows, credentials, views, or production jobs.
-- For inspection and empty local examples only. This is not a complete migration or raw database.
PRAGMA foreign_keys = ON;

CREATE TABLE news (
                article_id TEXT PRIMARY KEY,
                source TEXT NOT NULL,
                title TEXT NOT NULL,
                content TEXT NOT NULL,
                publish_time TEXT NOT NULL,
                crawl_time TEXT NOT NULL,
                url TEXT NOT NULL UNIQUE,
                language TEXT NOT NULL
            );

CREATE TABLE ingested(article_id TEXT PRIMARY KEY REFERENCES news(article_id),origin TEXT NOT NULL,first_seen TEXT NOT NULL);

CREATE TABLE time_basis(article_id TEXT PRIMARY KEY REFERENCES news(article_id),original_date TEXT NOT NULL,publication_basis TEXT NOT NULL);

CREATE TABLE source_revision(article_id TEXT PRIMARY KEY REFERENCES news(article_id),modified_at TEXT NOT NULL);

CREATE TABLE runs(id INTEGER PRIMARY KEY,source TEXT NOT NULL,started TEXT NOT NULL,finished TEXT,status TEXT,inserted INTEGER DEFAULT 0,details TEXT);

CREATE TABLE cloud_feed_checks(commit_id TEXT,source TEXT,cloud_at TEXT,local_at TEXT,run_id INTEGER,PRIMARY KEY(commit_id,source));

CREATE TABLE cloud_news_receipts(
          article_id TEXT PRIMARY KEY REFERENCES news(article_id), received_at TEXT NOT NULL);

CREATE TABLE gvs_features (
        article_id TEXT NOT NULL, asset TEXT NOT NULL, scored_at TEXT NOT NULL,
        available_at TEXT NOT NULL, replay_at TEXT NOT NULL, event_key TEXT NOT NULL,
        relevant INTEGER NOT NULL CHECK(relevant IN (0,1)), rule_version TEXT NOT NULL,
        scoring_method TEXT NOT NULL, legacy_origin TEXT, evidence_json TEXT NOT NULL,
        supply_tight REAL, supply_ease REAL, demand_up REAL, demand_down REAL, risk_up REAL, risk_down REAL, local_exposure REAL, immediate REAL, outlook REAL, age_minutes REAL, fresh_1h REAL, fresh_6h REAL, pressure_1h REAL, pressure_6h REAL, replay_age_minutes REAL, replay_fresh_1h REAL, replay_fresh_6h REAL, replay_pressure_1h REAL, replay_pressure_6h REAL, relevance_score REAL, n01 REAL, n02 REAL, n03 REAL, n04 REAL, n05 REAL, n06 REAL, q01_n01 REAL, q01_n02 REAL, q01_n03 REAL, q01_n04 REAL, q01_n05 REAL, q01_n06 REAL, q02 REAL,
        PRIMARY KEY(article_id, asset));

CREATE TABLE inputs(
      mode TEXT NOT NULL, asset TEXT NOT NULL, t TEXT NOT NULL, session TEXT NOT NULL,
      cutoff TEXT NOT NULL, bar_at TEXT NOT NULL, saved_at TEXT NOT NULL, coverage TEXT NOT NULL,
      article_ids TEXT NOT NULL, ret_1h_pp REAL, range_1h_pp REAL, ret_3h_pp REAL, vol_6h_pp REAL, peer_ret_1h_pp REAL, ny_hour_sin REAL, ny_hour_cos REAL, events_1h REAL, events_6h REAL, supply_tight REAL, supply_ease REAL, demand_up REAL, demand_down REAL, risk_up REAL, risk_down REAL, local_exposure REAL, immediate REAL, outlook REAL, age_minutes REAL, fresh_1h REAL, fresh_6h REAL, pressure_1h REAL, pressure_6h REAL,
      PRIMARY KEY(mode,asset,t), CHECK(bar_at<cutoff AND cutoff<t),
      CHECK(mode='replay' OR saved_at<t));

CREATE TABLE outcomes(
      mode TEXT NOT NULL, asset TEXT NOT NULL, t TEXT NOT NULL, target_at TEXT NOT NULL,
      price REAL NOT NULL, future_price REAL NOT NULL, y_pp REAL NOT NULL, known_at TEXT NOT NULL,
      PRIMARY KEY(mode,asset,t), FOREIGN KEY(mode,asset,t) REFERENCES inputs(mode,asset,t),
      CHECK(target_at>t AND known_at>=target_at));

CREATE TABLE forecasts(
      mode TEXT NOT NULL,asset TEXT NOT NULL,t TEXT NOT NULL,model TEXT NOT NULL,
      features TEXT NOT NULL, prediction_pp REAL NOT NULL, made_at TEXT NOT NULL,
      train_rows INTEGER NOT NULL, last_label TEXT NOT NULL, version TEXT NOT NULL,
      PRIMARY KEY(mode,asset,t,model,features,version),
      FOREIGN KEY(mode,asset,t) REFERENCES inputs(mode,asset,t),
      CHECK(mode='replay' OR made_at<t));
