import { MigrateUpArgs, MigrateDownArgs, sql } from '@payloadcms/db-postgres'

export async function up({ db, payload, req }: MigrateUpArgs): Promise<void> {
  await db.execute(sql`
   CREATE TYPE "public"."enum_users_roles" AS ENUM('reader', 'editor', 'admin');
  CREATE TYPE "public"."enum_books_artifacts_format" AS ENUM('docx', 'epub', 'pdf', 'txt');
  CREATE TYPE "public"."enum_books_conversion_sources_kind" AS ENUM('pdf', 'docx', 'epub', 'text');
  CREATE TYPE "public"."enum_books_language" AS ENUM('zh-Hans', 'zh-Hant', 'en', 'zh-en');
  CREATE TYPE "public"."enum_books_generated_cover_state" AS ENUM('pending', 'rendering', 'ready', 'failed');
  CREATE TYPE "public"."enum_books_rights_status" AS ENUM('public_domain', 'licensed', 'permission_granted', 'user_owned', 'restricted', 'unknown');
  CREATE TYPE "public"."enum_books_visibility" AS ENUM('public', 'private');
  CREATE TYPE "public"."enum_books_review_state" AS ENUM('unsubmitted', 'submitted', 'approved', 'rejected');
  CREATE TYPE "public"."enum_books_status" AS ENUM('draft', 'in_production', 'published');
  CREATE TYPE "public"."enum_books_conversion_state" AS ENUM('none', 'draft', 'queued', 'ocr', 'ocr_ready', 'mastering', 'master_ready', 'formatting', 'ready', 'failed');
  CREATE TYPE "public"."enum_books_conversion_plan" AS ENUM('convert', 'as_is');
  CREATE TYPE "public"."enum_books_conversion_goal" AS ENUM('master', 'editions');
  CREATE TYPE "public"."enum_books_conversion_correction_state" AS ENUM('none', 'pending', 'running', 'ready', 'decided', 'applying', 'applied', 'failed');
  CREATE TYPE "public"."enum_books_conversion_source_kind" AS ENUM('pdf', 'docx', 'epub', 'text');
  CREATE TYPE "public"."enum_book_collections_child_order" AS ENUM('alphabetical', 'sequence');
  CREATE TYPE "public"."enum_credit_ledger_reason" AS ENUM('signup', 'monthly_active', 'monthly_inactive', 'unlock', 'resend', 'uploader_share', 'purchase', 'adjustment');
  CREATE TYPE "public"."enum_credit_purchases_status" AS ENUM('pending', 'paid', 'failed', 'expired');
  CREATE TABLE "users_roles" (
  	"order" integer NOT NULL,
  	"parent_id" integer NOT NULL,
  	"value" "enum_users_roles",
  	"id" serial PRIMARY KEY NOT NULL
  );
  
  CREATE TABLE "users_sessions" (
  	"_order" integer NOT NULL,
  	"_parent_id" integer NOT NULL,
  	"id" varchar PRIMARY KEY NOT NULL,
  	"created_at" timestamp(3) with time zone,
  	"expires_at" timestamp(3) with time zone NOT NULL
  );
  
  CREATE TABLE "users" (
  	"id" serial PRIMARY KEY NOT NULL,
  	"display_name" varchar,
  	"kindle_email" varchar,
  	"google_id" varchar,
  	"avatar_url" varchar,
  	"credits" numeric DEFAULT 10,
  	"credit_share_points" numeric DEFAULT 0,
  	"credits_granted_through" varchar,
  	"updated_at" timestamp(3) with time zone DEFAULT now() NOT NULL,
  	"created_at" timestamp(3) with time zone DEFAULT now() NOT NULL,
  	"enable_a_p_i_key" boolean,
  	"api_key" varchar,
  	"api_key_index" varchar,
  	"email" varchar NOT NULL,
  	"reset_password_token" varchar,
  	"reset_password_expiration" timestamp(3) with time zone,
  	"salt" varchar,
  	"hash" varchar,
  	"login_attempts" numeric DEFAULT 0,
  	"lock_until" timestamp(3) with time zone
  );
  
  CREATE TABLE "media" (
  	"id" serial PRIMARY KEY NOT NULL,
  	"alt" varchar NOT NULL,
  	"prefix" varchar DEFAULT 'covers',
  	"updated_at" timestamp(3) with time zone DEFAULT now() NOT NULL,
  	"created_at" timestamp(3) with time zone DEFAULT now() NOT NULL,
  	"url" varchar,
  	"thumbnail_u_r_l" varchar,
  	"filename" varchar,
  	"mime_type" varchar,
  	"filesize" numeric,
  	"width" numeric,
  	"height" numeric,
  	"focal_x" numeric,
  	"focal_y" numeric
  );
  
  CREATE TABLE "books_artifacts" (
  	"_order" integer NOT NULL,
  	"_parent_id" integer NOT NULL,
  	"id" varchar PRIMARY KEY NOT NULL,
  	"format" "enum_books_artifacts_format" NOT NULL,
  	"storage_key" varchar NOT NULL,
  	"bytes" numeric,
  	"checksum" varchar,
  	"downloadable" boolean DEFAULT true
  );
  
  CREATE TABLE "books_conversion_sources" (
  	"_order" integer NOT NULL,
  	"_parent_id" integer NOT NULL,
  	"id" varchar PRIMARY KEY NOT NULL,
  	"kind" "enum_books_conversion_sources_kind" NOT NULL,
  	"storage_key" varchar NOT NULL,
  	"filename" varchar,
  	"bytes" numeric,
  	"added_at" timestamp(3) with time zone
  );
  
  CREATE TABLE "books" (
  	"id" serial PRIMARY KEY NOT NULL,
  	"title" varchar NOT NULL,
  	"slug" varchar NOT NULL,
  	"subtitle" varchar,
  	"author" varchar,
  	"language" "enum_books_language" DEFAULT 'zh-Hans',
  	"description" varchar,
  	"cover_id" integer,
  	"generated_cover_state" "enum_books_generated_cover_state" DEFAULT 'pending',
  	"generated_cover_key" varchar,
  	"generated_cover_candidates" numeric DEFAULT 1,
  	"generated_cover_page" numeric DEFAULT 1,
  	"rights_status" "enum_books_rights_status" DEFAULT 'public_domain' NOT NULL,
  	"level" numeric DEFAULT 20 NOT NULL,
  	"visibility" "enum_books_visibility" DEFAULT 'public' NOT NULL,
  	"owner_id" integer,
  	"review_state" "enum_books_review_state" DEFAULT 'unsubmitted' NOT NULL,
  	"review_submitted_at" timestamp(3) with time zone,
  	"review_proposed_level" numeric,
  	"review_reviewed_by_id" integer,
  	"review_note" varchar,
  	"status" "enum_books_status" DEFAULT 'draft' NOT NULL,
  	"page_count" numeric,
  	"estimated_pages" numeric,
  	"price_credits" numeric,
  	"conversion_state" "enum_books_conversion_state" DEFAULT 'none',
  	"conversion_source_hash" varchar,
  	"conversion_plan" "enum_books_conversion_plan" DEFAULT 'convert',
  	"conversion_goal" "enum_books_conversion_goal" DEFAULT 'editions',
  	"conversion_ai_correction" boolean DEFAULT false,
  	"conversion_correction_state" "enum_books_conversion_correction_state" DEFAULT 'none',
  	"conversion_correction_suggestions_key" varchar,
  	"conversion_correction_decisions_key" varchar,
  	"conversion_correction_count" numeric,
  	"conversion_correction_adopted" numeric,
  	"conversion_correction_message" varchar,
  	"conversion_source_kind" "enum_books_conversion_source_kind",
  	"conversion_source_key" varchar,
  	"conversion_source_filename" varchar,
  	"conversion_started_at" timestamp(3) with time zone,
  	"conversion_job_id" varchar,
  	"conversion_export_job" varchar,
  	"conversion_export_asset" varchar,
  	"conversion_export_started_at" timestamp(3) with time zone,
  	"conversion_export_retries" numeric DEFAULT 0,
  	"conversion_message" varchar,
  	"collection_id" integer,
  	"collection_order" numeric,
  	"updated_at" timestamp(3) with time zone DEFAULT now() NOT NULL,
  	"created_at" timestamp(3) with time zone DEFAULT now() NOT NULL
  );
  
  CREATE TABLE "book_collections" (
  	"id" serial PRIMARY KEY NOT NULL,
  	"title" varchar NOT NULL,
  	"slug" varchar NOT NULL,
  	"description" varchar,
  	"parent_id" integer,
  	"child_order" "enum_book_collections_child_order" DEFAULT 'alphabetical',
  	"sort_order" numeric,
  	"updated_at" timestamp(3) with time zone DEFAULT now() NOT NULL,
  	"created_at" timestamp(3) with time zone DEFAULT now() NOT NULL
  );
  
  CREATE TABLE "downloads" (
  	"id" serial PRIMARY KEY NOT NULL,
  	"user_id" integer NOT NULL,
  	"book_id" integer NOT NULL,
  	"format" varchar NOT NULL,
  	"credits_paid" numeric,
  	"updated_at" timestamp(3) with time zone DEFAULT now() NOT NULL,
  	"created_at" timestamp(3) with time zone DEFAULT now() NOT NULL
  );
  
  CREATE TABLE "entitlements" (
  	"id" serial PRIMARY KEY NOT NULL,
  	"user_id" integer NOT NULL,
  	"book_id" integer NOT NULL,
  	"credits_paid" numeric NOT NULL,
  	"updated_at" timestamp(3) with time zone DEFAULT now() NOT NULL,
  	"created_at" timestamp(3) with time zone DEFAULT now() NOT NULL
  );
  
  CREATE TABLE "credit_ledger" (
  	"id" serial PRIMARY KEY NOT NULL,
  	"user_id" integer NOT NULL,
  	"delta" numeric NOT NULL,
  	"reason" "enum_credit_ledger_reason" NOT NULL,
  	"book_id" integer,
  	"month" varchar,
  	"balance_after" numeric,
  	"updated_at" timestamp(3) with time zone DEFAULT now() NOT NULL,
  	"created_at" timestamp(3) with time zone DEFAULT now() NOT NULL
  );
  
  CREATE TABLE "credit_purchases" (
  	"id" serial PRIMARY KEY NOT NULL,
  	"user_id" integer NOT NULL,
  	"order_id" varchar NOT NULL,
  	"credits" numeric NOT NULL,
  	"price_usd" numeric NOT NULL,
  	"pay_currency" varchar NOT NULL,
  	"provider_payment_id" varchar,
  	"pay_address" varchar,
  	"pay_amount" varchar,
  	"status" "enum_credit_purchases_status" DEFAULT 'pending' NOT NULL,
  	"expires_at" timestamp(3) with time zone,
  	"credited_at" timestamp(3) with time zone,
  	"updated_at" timestamp(3) with time zone DEFAULT now() NOT NULL,
  	"created_at" timestamp(3) with time zone DEFAULT now() NOT NULL
  );
  
  CREATE TABLE "reading_progress" (
  	"id" serial PRIMARY KEY NOT NULL,
  	"user_id" integer NOT NULL,
  	"book_id" integer NOT NULL,
  	"started_at" timestamp(3) with time zone NOT NULL,
  	"updated_at" timestamp(3) with time zone DEFAULT now() NOT NULL,
  	"created_at" timestamp(3) with time zone DEFAULT now() NOT NULL
  );
  
  CREATE TABLE "payload_kv" (
  	"id" serial PRIMARY KEY NOT NULL,
  	"key" varchar NOT NULL,
  	"data" jsonb NOT NULL
  );
  
  CREATE TABLE "payload_locked_documents" (
  	"id" serial PRIMARY KEY NOT NULL,
  	"global_slug" varchar,
  	"updated_at" timestamp(3) with time zone DEFAULT now() NOT NULL,
  	"created_at" timestamp(3) with time zone DEFAULT now() NOT NULL
  );
  
  CREATE TABLE "payload_locked_documents_rels" (
  	"id" serial PRIMARY KEY NOT NULL,
  	"order" integer,
  	"parent_id" integer NOT NULL,
  	"path" varchar NOT NULL,
  	"users_id" integer,
  	"media_id" integer,
  	"books_id" integer,
  	"book_collections_id" integer,
  	"downloads_id" integer,
  	"entitlements_id" integer,
  	"credit_ledger_id" integer,
  	"credit_purchases_id" integer,
  	"reading_progress_id" integer
  );
  
  CREATE TABLE "payload_preferences" (
  	"id" serial PRIMARY KEY NOT NULL,
  	"key" varchar,
  	"value" jsonb,
  	"updated_at" timestamp(3) with time zone DEFAULT now() NOT NULL,
  	"created_at" timestamp(3) with time zone DEFAULT now() NOT NULL
  );
  
  CREATE TABLE "payload_preferences_rels" (
  	"id" serial PRIMARY KEY NOT NULL,
  	"order" integer,
  	"parent_id" integer NOT NULL,
  	"path" varchar NOT NULL,
  	"users_id" integer
  );
  
  CREATE TABLE "payload_migrations" (
  	"id" serial PRIMARY KEY NOT NULL,
  	"name" varchar,
  	"batch" numeric,
  	"updated_at" timestamp(3) with time zone DEFAULT now() NOT NULL,
  	"created_at" timestamp(3) with time zone DEFAULT now() NOT NULL
  );
  
  ALTER TABLE "users_roles" ADD CONSTRAINT "users_roles_parent_fk" FOREIGN KEY ("parent_id") REFERENCES "public"."users"("id") ON DELETE cascade ON UPDATE no action;
  ALTER TABLE "users_sessions" ADD CONSTRAINT "users_sessions_parent_id_fk" FOREIGN KEY ("_parent_id") REFERENCES "public"."users"("id") ON DELETE cascade ON UPDATE no action;
  ALTER TABLE "books_artifacts" ADD CONSTRAINT "books_artifacts_parent_id_fk" FOREIGN KEY ("_parent_id") REFERENCES "public"."books"("id") ON DELETE cascade ON UPDATE no action;
  ALTER TABLE "books_conversion_sources" ADD CONSTRAINT "books_conversion_sources_parent_id_fk" FOREIGN KEY ("_parent_id") REFERENCES "public"."books"("id") ON DELETE cascade ON UPDATE no action;
  ALTER TABLE "books" ADD CONSTRAINT "books_cover_id_media_id_fk" FOREIGN KEY ("cover_id") REFERENCES "public"."media"("id") ON DELETE set null ON UPDATE no action;
  ALTER TABLE "books" ADD CONSTRAINT "books_owner_id_users_id_fk" FOREIGN KEY ("owner_id") REFERENCES "public"."users"("id") ON DELETE set null ON UPDATE no action;
  ALTER TABLE "books" ADD CONSTRAINT "books_review_reviewed_by_id_users_id_fk" FOREIGN KEY ("review_reviewed_by_id") REFERENCES "public"."users"("id") ON DELETE set null ON UPDATE no action;
  ALTER TABLE "books" ADD CONSTRAINT "books_collection_id_book_collections_id_fk" FOREIGN KEY ("collection_id") REFERENCES "public"."book_collections"("id") ON DELETE set null ON UPDATE no action;
  ALTER TABLE "book_collections" ADD CONSTRAINT "book_collections_parent_id_book_collections_id_fk" FOREIGN KEY ("parent_id") REFERENCES "public"."book_collections"("id") ON DELETE set null ON UPDATE no action;
  ALTER TABLE "downloads" ADD CONSTRAINT "downloads_user_id_users_id_fk" FOREIGN KEY ("user_id") REFERENCES "public"."users"("id") ON DELETE set null ON UPDATE no action;
  ALTER TABLE "downloads" ADD CONSTRAINT "downloads_book_id_books_id_fk" FOREIGN KEY ("book_id") REFERENCES "public"."books"("id") ON DELETE set null ON UPDATE no action;
  ALTER TABLE "entitlements" ADD CONSTRAINT "entitlements_user_id_users_id_fk" FOREIGN KEY ("user_id") REFERENCES "public"."users"("id") ON DELETE set null ON UPDATE no action;
  ALTER TABLE "entitlements" ADD CONSTRAINT "entitlements_book_id_books_id_fk" FOREIGN KEY ("book_id") REFERENCES "public"."books"("id") ON DELETE set null ON UPDATE no action;
  ALTER TABLE "credit_ledger" ADD CONSTRAINT "credit_ledger_user_id_users_id_fk" FOREIGN KEY ("user_id") REFERENCES "public"."users"("id") ON DELETE set null ON UPDATE no action;
  ALTER TABLE "credit_ledger" ADD CONSTRAINT "credit_ledger_book_id_books_id_fk" FOREIGN KEY ("book_id") REFERENCES "public"."books"("id") ON DELETE set null ON UPDATE no action;
  ALTER TABLE "credit_purchases" ADD CONSTRAINT "credit_purchases_user_id_users_id_fk" FOREIGN KEY ("user_id") REFERENCES "public"."users"("id") ON DELETE set null ON UPDATE no action;
  ALTER TABLE "reading_progress" ADD CONSTRAINT "reading_progress_user_id_users_id_fk" FOREIGN KEY ("user_id") REFERENCES "public"."users"("id") ON DELETE set null ON UPDATE no action;
  ALTER TABLE "reading_progress" ADD CONSTRAINT "reading_progress_book_id_books_id_fk" FOREIGN KEY ("book_id") REFERENCES "public"."books"("id") ON DELETE set null ON UPDATE no action;
  ALTER TABLE "payload_locked_documents_rels" ADD CONSTRAINT "payload_locked_documents_rels_parent_fk" FOREIGN KEY ("parent_id") REFERENCES "public"."payload_locked_documents"("id") ON DELETE cascade ON UPDATE no action;
  ALTER TABLE "payload_locked_documents_rels" ADD CONSTRAINT "payload_locked_documents_rels_users_fk" FOREIGN KEY ("users_id") REFERENCES "public"."users"("id") ON DELETE cascade ON UPDATE no action;
  ALTER TABLE "payload_locked_documents_rels" ADD CONSTRAINT "payload_locked_documents_rels_media_fk" FOREIGN KEY ("media_id") REFERENCES "public"."media"("id") ON DELETE cascade ON UPDATE no action;
  ALTER TABLE "payload_locked_documents_rels" ADD CONSTRAINT "payload_locked_documents_rels_books_fk" FOREIGN KEY ("books_id") REFERENCES "public"."books"("id") ON DELETE cascade ON UPDATE no action;
  ALTER TABLE "payload_locked_documents_rels" ADD CONSTRAINT "payload_locked_documents_rels_book_collections_fk" FOREIGN KEY ("book_collections_id") REFERENCES "public"."book_collections"("id") ON DELETE cascade ON UPDATE no action;
  ALTER TABLE "payload_locked_documents_rels" ADD CONSTRAINT "payload_locked_documents_rels_downloads_fk" FOREIGN KEY ("downloads_id") REFERENCES "public"."downloads"("id") ON DELETE cascade ON UPDATE no action;
  ALTER TABLE "payload_locked_documents_rels" ADD CONSTRAINT "payload_locked_documents_rels_entitlements_fk" FOREIGN KEY ("entitlements_id") REFERENCES "public"."entitlements"("id") ON DELETE cascade ON UPDATE no action;
  ALTER TABLE "payload_locked_documents_rels" ADD CONSTRAINT "payload_locked_documents_rels_credit_ledger_fk" FOREIGN KEY ("credit_ledger_id") REFERENCES "public"."credit_ledger"("id") ON DELETE cascade ON UPDATE no action;
  ALTER TABLE "payload_locked_documents_rels" ADD CONSTRAINT "payload_locked_documents_rels_credit_purchases_fk" FOREIGN KEY ("credit_purchases_id") REFERENCES "public"."credit_purchases"("id") ON DELETE cascade ON UPDATE no action;
  ALTER TABLE "payload_locked_documents_rels" ADD CONSTRAINT "payload_locked_documents_rels_reading_progress_fk" FOREIGN KEY ("reading_progress_id") REFERENCES "public"."reading_progress"("id") ON DELETE cascade ON UPDATE no action;
  ALTER TABLE "payload_preferences_rels" ADD CONSTRAINT "payload_preferences_rels_parent_fk" FOREIGN KEY ("parent_id") REFERENCES "public"."payload_preferences"("id") ON DELETE cascade ON UPDATE no action;
  ALTER TABLE "payload_preferences_rels" ADD CONSTRAINT "payload_preferences_rels_users_fk" FOREIGN KEY ("users_id") REFERENCES "public"."users"("id") ON DELETE cascade ON UPDATE no action;
  CREATE INDEX "users_roles_order_idx" ON "users_roles" USING btree ("order");
  CREATE INDEX "users_roles_parent_idx" ON "users_roles" USING btree ("parent_id");
  CREATE INDEX "users_sessions_order_idx" ON "users_sessions" USING btree ("_order");
  CREATE INDEX "users_sessions_parent_id_idx" ON "users_sessions" USING btree ("_parent_id");
  CREATE UNIQUE INDEX "users_google_id_idx" ON "users" USING btree ("google_id");
  CREATE INDEX "users_updated_at_idx" ON "users" USING btree ("updated_at");
  CREATE INDEX "users_created_at_idx" ON "users" USING btree ("created_at");
  CREATE UNIQUE INDEX "users_email_idx" ON "users" USING btree ("email");
  CREATE INDEX "media_updated_at_idx" ON "media" USING btree ("updated_at");
  CREATE INDEX "media_created_at_idx" ON "media" USING btree ("created_at");
  CREATE UNIQUE INDEX "media_filename_idx" ON "media" USING btree ("filename");
  CREATE INDEX "books_artifacts_order_idx" ON "books_artifacts" USING btree ("_order");
  CREATE INDEX "books_artifacts_parent_id_idx" ON "books_artifacts" USING btree ("_parent_id");
  CREATE INDEX "books_conversion_sources_order_idx" ON "books_conversion_sources" USING btree ("_order");
  CREATE INDEX "books_conversion_sources_parent_id_idx" ON "books_conversion_sources" USING btree ("_parent_id");
  CREATE UNIQUE INDEX "books_title_idx" ON "books" USING btree ("title");
  CREATE UNIQUE INDEX "books_slug_idx" ON "books" USING btree ("slug");
  CREATE INDEX "books_author_idx" ON "books" USING btree ("author");
  CREATE INDEX "books_cover_idx" ON "books" USING btree ("cover_id");
  CREATE INDEX "books_generated_cover_generated_cover_state_idx" ON "books" USING btree ("generated_cover_state");
  CREATE INDEX "books_rights_status_idx" ON "books" USING btree ("rights_status");
  CREATE INDEX "books_level_idx" ON "books" USING btree ("level");
  CREATE INDEX "books_visibility_idx" ON "books" USING btree ("visibility");
  CREATE INDEX "books_owner_idx" ON "books" USING btree ("owner_id");
  CREATE INDEX "books_review_review_state_idx" ON "books" USING btree ("review_state");
  CREATE INDEX "books_review_review_reviewed_by_idx" ON "books" USING btree ("review_reviewed_by_id");
  CREATE INDEX "books_page_count_idx" ON "books" USING btree ("page_count");
  CREATE INDEX "books_price_credits_idx" ON "books" USING btree ("price_credits");
  CREATE INDEX "books_conversion_conversion_state_idx" ON "books" USING btree ("conversion_state");
  CREATE INDEX "books_conversion_conversion_source_hash_idx" ON "books" USING btree ("conversion_source_hash");
  CREATE INDEX "books_conversion_correction_conversion_correction_state_idx" ON "books" USING btree ("conversion_correction_state");
  CREATE INDEX "books_conversion_conversion_started_at_idx" ON "books" USING btree ("conversion_started_at");
  CREATE INDEX "books_collection_idx" ON "books" USING btree ("collection_id");
  CREATE INDEX "books_collection_order_idx" ON "books" USING btree ("collection_order");
  CREATE INDEX "books_updated_at_idx" ON "books" USING btree ("updated_at");
  CREATE INDEX "books_created_at_idx" ON "books" USING btree ("created_at");
  CREATE UNIQUE INDEX "book_collections_slug_idx" ON "book_collections" USING btree ("slug");
  CREATE INDEX "book_collections_parent_idx" ON "book_collections" USING btree ("parent_id");
  CREATE INDEX "book_collections_updated_at_idx" ON "book_collections" USING btree ("updated_at");
  CREATE INDEX "book_collections_created_at_idx" ON "book_collections" USING btree ("created_at");
  CREATE INDEX "downloads_user_idx" ON "downloads" USING btree ("user_id");
  CREATE INDEX "downloads_book_idx" ON "downloads" USING btree ("book_id");
  CREATE INDEX "downloads_updated_at_idx" ON "downloads" USING btree ("updated_at");
  CREATE INDEX "downloads_created_at_idx" ON "downloads" USING btree ("created_at");
  CREATE INDEX "user_createdAt_idx" ON "downloads" USING btree ("user_id","created_at");
  CREATE INDEX "entitlements_user_idx" ON "entitlements" USING btree ("user_id");
  CREATE INDEX "entitlements_book_idx" ON "entitlements" USING btree ("book_id");
  CREATE INDEX "entitlements_updated_at_idx" ON "entitlements" USING btree ("updated_at");
  CREATE INDEX "entitlements_created_at_idx" ON "entitlements" USING btree ("created_at");
  CREATE UNIQUE INDEX "user_book_idx" ON "entitlements" USING btree ("user_id","book_id");
  CREATE INDEX "credit_ledger_user_idx" ON "credit_ledger" USING btree ("user_id");
  CREATE INDEX "credit_ledger_reason_idx" ON "credit_ledger" USING btree ("reason");
  CREATE INDEX "credit_ledger_book_idx" ON "credit_ledger" USING btree ("book_id");
  CREATE INDEX "credit_ledger_month_idx" ON "credit_ledger" USING btree ("month");
  CREATE INDEX "credit_ledger_updated_at_idx" ON "credit_ledger" USING btree ("updated_at");
  CREATE INDEX "credit_ledger_created_at_idx" ON "credit_ledger" USING btree ("created_at");
  CREATE INDEX "user_createdAt_1_idx" ON "credit_ledger" USING btree ("user_id","created_at");
  CREATE INDEX "credit_purchases_user_idx" ON "credit_purchases" USING btree ("user_id");
  CREATE UNIQUE INDEX "credit_purchases_order_id_idx" ON "credit_purchases" USING btree ("order_id");
  CREATE INDEX "credit_purchases_provider_payment_id_idx" ON "credit_purchases" USING btree ("provider_payment_id");
  CREATE INDEX "credit_purchases_status_idx" ON "credit_purchases" USING btree ("status");
  CREATE INDEX "credit_purchases_updated_at_idx" ON "credit_purchases" USING btree ("updated_at");
  CREATE INDEX "credit_purchases_created_at_idx" ON "credit_purchases" USING btree ("created_at");
  CREATE INDEX "user_createdAt_2_idx" ON "credit_purchases" USING btree ("user_id","created_at");
  CREATE INDEX "reading_progress_user_idx" ON "reading_progress" USING btree ("user_id");
  CREATE INDEX "reading_progress_book_idx" ON "reading_progress" USING btree ("book_id");
  CREATE INDEX "reading_progress_updated_at_idx" ON "reading_progress" USING btree ("updated_at");
  CREATE INDEX "reading_progress_created_at_idx" ON "reading_progress" USING btree ("created_at");
  CREATE UNIQUE INDEX "book_user_idx" ON "reading_progress" USING btree ("book_id","user_id");
  CREATE UNIQUE INDEX "payload_kv_key_idx" ON "payload_kv" USING btree ("key");
  CREATE INDEX "payload_locked_documents_global_slug_idx" ON "payload_locked_documents" USING btree ("global_slug");
  CREATE INDEX "payload_locked_documents_updated_at_idx" ON "payload_locked_documents" USING btree ("updated_at");
  CREATE INDEX "payload_locked_documents_created_at_idx" ON "payload_locked_documents" USING btree ("created_at");
  CREATE INDEX "payload_locked_documents_rels_order_idx" ON "payload_locked_documents_rels" USING btree ("order");
  CREATE INDEX "payload_locked_documents_rels_parent_idx" ON "payload_locked_documents_rels" USING btree ("parent_id");
  CREATE INDEX "payload_locked_documents_rels_path_idx" ON "payload_locked_documents_rels" USING btree ("path");
  CREATE INDEX "payload_locked_documents_rels_users_id_idx" ON "payload_locked_documents_rels" USING btree ("users_id");
  CREATE INDEX "payload_locked_documents_rels_media_id_idx" ON "payload_locked_documents_rels" USING btree ("media_id");
  CREATE INDEX "payload_locked_documents_rels_books_id_idx" ON "payload_locked_documents_rels" USING btree ("books_id");
  CREATE INDEX "payload_locked_documents_rels_book_collections_id_idx" ON "payload_locked_documents_rels" USING btree ("book_collections_id");
  CREATE INDEX "payload_locked_documents_rels_downloads_id_idx" ON "payload_locked_documents_rels" USING btree ("downloads_id");
  CREATE INDEX "payload_locked_documents_rels_entitlements_id_idx" ON "payload_locked_documents_rels" USING btree ("entitlements_id");
  CREATE INDEX "payload_locked_documents_rels_credit_ledger_id_idx" ON "payload_locked_documents_rels" USING btree ("credit_ledger_id");
  CREATE INDEX "payload_locked_documents_rels_credit_purchases_id_idx" ON "payload_locked_documents_rels" USING btree ("credit_purchases_id");
  CREATE INDEX "payload_locked_documents_rels_reading_progress_id_idx" ON "payload_locked_documents_rels" USING btree ("reading_progress_id");
  CREATE INDEX "payload_preferences_key_idx" ON "payload_preferences" USING btree ("key");
  CREATE INDEX "payload_preferences_updated_at_idx" ON "payload_preferences" USING btree ("updated_at");
  CREATE INDEX "payload_preferences_created_at_idx" ON "payload_preferences" USING btree ("created_at");
  CREATE INDEX "payload_preferences_rels_order_idx" ON "payload_preferences_rels" USING btree ("order");
  CREATE INDEX "payload_preferences_rels_parent_idx" ON "payload_preferences_rels" USING btree ("parent_id");
  CREATE INDEX "payload_preferences_rels_path_idx" ON "payload_preferences_rels" USING btree ("path");
  CREATE INDEX "payload_preferences_rels_users_id_idx" ON "payload_preferences_rels" USING btree ("users_id");
  CREATE INDEX "payload_migrations_updated_at_idx" ON "payload_migrations" USING btree ("updated_at");
  CREATE INDEX "payload_migrations_created_at_idx" ON "payload_migrations" USING btree ("created_at");`)
}

export async function down({ db, payload, req }: MigrateDownArgs): Promise<void> {
  await db.execute(sql`
   DROP TABLE "users_roles" CASCADE;
  DROP TABLE "users_sessions" CASCADE;
  DROP TABLE "users" CASCADE;
  DROP TABLE "media" CASCADE;
  DROP TABLE "books_artifacts" CASCADE;
  DROP TABLE "books_conversion_sources" CASCADE;
  DROP TABLE "books" CASCADE;
  DROP TABLE "book_collections" CASCADE;
  DROP TABLE "downloads" CASCADE;
  DROP TABLE "entitlements" CASCADE;
  DROP TABLE "credit_ledger" CASCADE;
  DROP TABLE "credit_purchases" CASCADE;
  DROP TABLE "reading_progress" CASCADE;
  DROP TABLE "payload_kv" CASCADE;
  DROP TABLE "payload_locked_documents" CASCADE;
  DROP TABLE "payload_locked_documents_rels" CASCADE;
  DROP TABLE "payload_preferences" CASCADE;
  DROP TABLE "payload_preferences_rels" CASCADE;
  DROP TABLE "payload_migrations" CASCADE;
  DROP TYPE "public"."enum_users_roles";
  DROP TYPE "public"."enum_books_artifacts_format";
  DROP TYPE "public"."enum_books_conversion_sources_kind";
  DROP TYPE "public"."enum_books_language";
  DROP TYPE "public"."enum_books_generated_cover_state";
  DROP TYPE "public"."enum_books_rights_status";
  DROP TYPE "public"."enum_books_visibility";
  DROP TYPE "public"."enum_books_review_state";
  DROP TYPE "public"."enum_books_status";
  DROP TYPE "public"."enum_books_conversion_state";
  DROP TYPE "public"."enum_books_conversion_plan";
  DROP TYPE "public"."enum_books_conversion_goal";
  DROP TYPE "public"."enum_books_conversion_correction_state";
  DROP TYPE "public"."enum_books_conversion_source_kind";
  DROP TYPE "public"."enum_book_collections_child_order";
  DROP TYPE "public"."enum_credit_ledger_reason";
  DROP TYPE "public"."enum_credit_purchases_status";`)
}
