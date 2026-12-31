-- Tender Scanner tables. The scanner creates these itself on first run;
-- run this by hand only if its database user may not create tables.

create table if not exists tenders (
  bid_number        text primary key,
  url               text not null,
  title             text not null,
  description       text not null default '',
  department        text not null default '',
  ministry          text not null default '',
  quantity          integer,
  parent_bid_number text,
  bid_start_date    timestamptz,
  bid_end_date      timestamptz,
  status            text not null check (status in ('active', 'expiring', 'closed')),
  gem_stage         text,
  matched_keywords  text[] not null default '{}',
  matched_in        text[] not null default '{}',
  relevance         text not null default 'likely' check (relevance in ('likely', 'review')),
  match_snippet     text not null default '',
  first_seen_at     timestamptz not null,
  last_seen_at      timestamptz not null,
  first_seen_run    text
);
create index if not exists tenders_end_idx on tenders (bid_end_date);

create table if not exists scan_runs (
  run_id     text primary key,
  started_at timestamptz not null,
  body       jsonb not null
);

create table if not exists scan_state (
  id   integer primary key default 1 check (id = 1),
  body jsonb not null
);

-- Supabase exposes tables in "public" through its web API. Row level security with no policies
-- closes that door; the scanner connects directly as the table owner and is not affected.
alter table tenders    enable row level security;
alter table scan_runs  enable row level security;
alter table scan_state enable row level security;
