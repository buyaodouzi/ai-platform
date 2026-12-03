-- ============================================================
-- AI Platform 数据库初始化脚本
-- 兼容 docker-entrypoint-initdb.d（首次启动自动执行）与手动导入。
-- ============================================================

CREATE DATABASE IF NOT EXISTS `ai_platform`
  DEFAULT CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

CREATE USER IF NOT EXISTS 'ai_platform'@'%' IDENTIFIED BY 'ai_platform_pass';
GRANT ALL PRIVILEGES ON `ai_platform`.* TO 'ai_platform'@'%';
FLUSH PRIVILEGES;

USE `ai_platform`;

-- ------------------------------------------------------------
-- 用户表
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS `users` (
  `id`              INT UNSIGNED  NOT NULL AUTO_INCREMENT,
  `email`           VARCHAR(255)  NOT NULL,
  `username`        VARCHAR(64)   NOT NULL,
  `hashed_password` VARCHAR(255)  NOT NULL,
  `is_active`       TINYINT(1)    NOT NULL DEFAULT 1,
  `is_superuser`    TINYINT(1)    NOT NULL DEFAULT 0,
  `created_at`      DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `updated_at`      DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_users_email` (`email`),
  UNIQUE KEY `uq_users_username` (`username`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ------------------------------------------------------------
-- 工作区表
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS `workspaces` (
  `id`         INT UNSIGNED  NOT NULL AUTO_INCREMENT,
  `name`       VARCHAR(128)  NOT NULL,
  `created_at` DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `updated_at` DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ------------------------------------------------------------
-- 会话表
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS `conversations` (
  `id`           INT UNSIGNED  NOT NULL AUTO_INCREMENT,
  `title`        VARCHAR(255)  NOT NULL DEFAULT '新对话',
  `user_id`      INT UNSIGNED  NOT NULL,
  `workspace_id` INT UNSIGNED  NULL,
  `model`            VARCHAR(128)  NOT NULL DEFAULT 'deepseek-v4-flash',
  `reasoning_level`  VARCHAR(32)   NOT NULL DEFAULT 'medium',
  `created_at`       DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `updated_at`   DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  KEY `idx_conversations_user_id` (`user_id`),
  KEY `idx_conversations_workspace_id` (`workspace_id`),
  CONSTRAINT `fk_conversations_user` FOREIGN KEY (`user_id`) REFERENCES `users` (`id`) ON DELETE CASCADE,
  CONSTRAINT `fk_conversations_workspace` FOREIGN KEY (`workspace_id`) REFERENCES `workspaces` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ------------------------------------------------------------
-- 消息表
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS `messages` (
  `id`              INT UNSIGNED  NOT NULL AUTO_INCREMENT,
  `conversation_id` INT UNSIGNED  NOT NULL,
  `role`            VARCHAR(16)   NOT NULL,  -- system / user / assistant
  `content`         TEXT          NOT NULL,
  `reasoning_content` TEXT        NULL,
  `created_at`      DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  KEY `idx_messages_conversation_id` (`conversation_id`),
  CONSTRAINT `fk_messages_conversation` FOREIGN KEY (`conversation_id`) REFERENCES `conversations` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ------------------------------------------------------------
-- 内置工作区（种子数据）
-- ------------------------------------------------------------
INSERT INTO `workspaces` (`name`) VALUES ('工作区');
