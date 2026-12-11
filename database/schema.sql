-- 第 8 组 · 工程开发库 · 在空库上初始化
-- 在空的目标库中运行。招录项目与公文循环引用，先建两表，再加来源公文外键。
CREATE DATABASE IF NOT EXISTS `公务员报考_第8组_开发`
    CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_bin;
USE `公务员报考_第8组_开发`;
SET NAMES utf8mb4;

CREATE TABLE `机关` (
    `地区` VARCHAR(64) NOT NULL,
    `名称` VARCHAR(128) NOT NULL,
    `性质` VARCHAR(64),
    PRIMARY KEY (`地区`, `名称`)
) ENGINE=InnoDB;

CREATE TABLE `招录项目` (
    `项目名称` VARCHAR(128) NOT NULL,
    `组织机关地区` VARCHAR(64) NOT NULL,
    `组织机关名称` VARCHAR(128) NOT NULL,
    `年度` SMALLINT UNSIGNED,
    `来源公文URL` VARCHAR(2048) CHARACTER SET ascii COLLATE ascii_bin,
    `报名开始时间` DATETIME,
    `报名截止时间` DATETIME,
    `考试类型` VARCHAR(64),
    `考试时间` VARCHAR(255) COMMENT '可记录多个考试环节及时间段',
    PRIMARY KEY (`项目名称`),
    CONSTRAINT fk_project_agency FOREIGN KEY (`组织机关地区`, `组织机关名称`)
        REFERENCES `机关` (`地区`, `名称`),
    CONSTRAINT ck_project_signup CHECK (`报名开始时间` <= `报名截止时间`)
) ENGINE=InnoDB;

CREATE TABLE `公文` (
    `URL` VARCHAR(2048) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    `项目名称` VARCHAR(128) NOT NULL,
    `标题` VARCHAR(255),
    `类型` VARCHAR(64),
    `正文` LONGTEXT,
    `文件校验值` CHAR(64) CHARACTER SET ascii COLLATE ascii_bin COMMENT '归档文件的 SHA-256 十六进制值',
    `发布时间` DATETIME,
    PRIMARY KEY (`URL`),
    CONSTRAINT fk_document_project FOREIGN KEY (`项目名称`)
        REFERENCES `招录项目` (`项目名称`)
) ENGINE=InnoDB;

-- 导入时先创建项目（来源公文 URL 留空），再登记公文，最后回填 URL。
ALTER TABLE `招录项目`
    ADD CONSTRAINT fk_project_source FOREIGN KEY (`来源公文URL`)
        REFERENCES `公文` (`URL`);

CREATE TABLE `职位` (
    `项目名称` VARCHAR(128) NOT NULL,
    `主招录机关地区` VARCHAR(64) NOT NULL,
    `主招录机关名称` VARCHAR(128) NOT NULL,
    `职位代码` VARCHAR(32) NOT NULL,
    `职位名称` VARCHAR(128),
    `职责` TEXT,
    `招录人数` INT UNSIGNED,
    `用人部门` VARCHAR(128),
    `职位类别` VARCHAR(64),
    `职位层级` VARCHAR(64),
    `工作地点` VARCHAR(255),
    `落户地点` VARCHAR(255),
    PRIMARY KEY (`项目名称`, `主招录机关地区`, `主招录机关名称`, `职位代码`),
    CONSTRAINT fk_job_project FOREIGN KEY (`项目名称`)
        REFERENCES `招录项目` (`项目名称`),
    CONSTRAINT fk_job_agency FOREIGN KEY (`主招录机关地区`, `主招录机关名称`)
        REFERENCES `机关` (`地区`, `名称`)
) ENGINE=InnoDB;

CREATE TABLE `报考资格` (
    `项目名称` VARCHAR(128) NOT NULL,
    `主招录机关地区` VARCHAR(64) NOT NULL,
    `主招录机关名称` VARCHAR(128) NOT NULL,
    `职位代码` VARCHAR(32) NOT NULL,
    `条件序号` INT UNSIGNED NOT NULL,
    `学历要求` VARCHAR(255),
    `专业适用学历层次` VARCHAR(32),
    `专业要求原文` TEXT,
    `专业要求状态` ENUM('未提供', '不限', '已核对条目', '部分核对', '待核验'),
    `年龄下限` TINYINT UNSIGNED,
    `年龄上限` TINYINT UNSIGNED,
    `性别要求` VARCHAR(64),
    `政治面貌要求` VARCHAR(128),
    `户籍要求` VARCHAR(255),
    `生源地要求` VARCHAR(255),
    `基层工作最低月数` SMALLINT UNSIGNED,
    `资格证书要求` TEXT,
    `其他资格要求` TEXT,
    PRIMARY KEY (`项目名称`, `主招录机关地区`, `主招录机关名称`, `职位代码`, `条件序号`),
    CONSTRAINT fk_qualification_job FOREIGN KEY
        (`项目名称`, `主招录机关地区`, `主招录机关名称`, `职位代码`)
        REFERENCES `职位` (`项目名称`, `主招录机关地区`, `主招录机关名称`, `职位代码`),
    CONSTRAINT ck_qualification_sequence CHECK (`条件序号` > 0),
    CONSTRAINT ck_qualification_age CHECK (`年龄下限` <= `年龄上限`)
) ENGINE=InnoDB;

CREATE TABLE `专业` (
    `学历层次` VARCHAR(32) NOT NULL,
    `专业代码` VARCHAR(32) NOT NULL,
    `学科大类` VARCHAR(128),
    `专业名称` VARCHAR(128),
    PRIMARY KEY (`学历层次`, `专业代码`)
) ENGINE=InnoDB;

CREATE TABLE `用户` (
    `账号` VARCHAR(128) NOT NULL,
    `最高学历` VARCHAR(64),
    `政治面貌` VARCHAR(64),
    `学位` VARCHAR(64),
    `意向地区` VARCHAR(255),
    `岗位兴趣` TEXT,
    `称呼` VARCHAR(128),
    `性别` VARCHAR(32),
    `出生年月` DATE COMMENT '以当月 1 日存储，仅表示年月',
    `毕业院校` VARCHAR(128),
    PRIMARY KEY (`账号`),
    CONSTRAINT ck_user_birth_month CHECK (DAYOFMONTH(`出生年月`) = 1)
) ENGINE=InnoDB;

CREATE TABLE `公文来源` (
    `机关地区` VARCHAR(64) NOT NULL,
    `机关名称` VARCHAR(128) NOT NULL,
    `URL` VARCHAR(2048) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    PRIMARY KEY (`机关地区`, `机关名称`, `URL`),
    CONSTRAINT fk_source_agency FOREIGN KEY (`机关地区`, `机关名称`)
        REFERENCES `机关` (`地区`, `名称`),
    CONSTRAINT fk_source_document FOREIGN KEY (`URL`) REFERENCES `公文` (`URL`)
) ENGINE=InnoDB;

CREATE TABLE `职位公文` (
    `URL` VARCHAR(2048) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    `主招录机关地区` VARCHAR(64) NOT NULL,
    `主招录机关名称` VARCHAR(128) NOT NULL,
    `职位代码` VARCHAR(32) NOT NULL,
    `工作表` VARCHAR(64),
    PRIMARY KEY (`URL`, `主招录机关地区`, `主招录机关名称`, `职位代码`),
    KEY ix_job_document_job (`主招录机关地区`, `主招录机关名称`, `职位代码`),
    CONSTRAINT fk_job_document_document FOREIGN KEY (`URL`) REFERENCES `公文` (`URL`)
) ENGINE=InnoDB;

CREATE TABLE `资格专业要求` (
    `项目名称` VARCHAR(128) NOT NULL,
    `主招录机关地区` VARCHAR(64) NOT NULL,
    `主招录机关名称` VARCHAR(128) NOT NULL,
    `职位代码` VARCHAR(32) NOT NULL,
    `条件序号` INT UNSIGNED NOT NULL,
    `专业学历层次` VARCHAR(32) NOT NULL,
    `专业代码` VARCHAR(32) NOT NULL,
    PRIMARY KEY (`项目名称`, `主招录机关地区`, `主招录机关名称`, `职位代码`, `条件序号`, `专业学历层次`, `专业代码`),
    CONSTRAINT fk_qualification_major_qualification FOREIGN KEY
        (`项目名称`, `主招录机关地区`, `主招录机关名称`, `职位代码`, `条件序号`)
        REFERENCES `报考资格`
        (`项目名称`, `主招录机关地区`, `主招录机关名称`, `职位代码`, `条件序号`),
    CONSTRAINT fk_qualification_major_major FOREIGN KEY (`专业学历层次`, `专业代码`)
        REFERENCES `专业` (`学历层次`, `专业代码`)
) ENGINE=InnoDB;

CREATE TABLE `用户专业` (
    `账号` VARCHAR(128) NOT NULL,
    `专业学历层次` VARCHAR(32) NOT NULL,
    `专业代码` VARCHAR(32) NOT NULL,
    PRIMARY KEY (`账号`, `专业学历层次`, `专业代码`),
    CONSTRAINT fk_user_major_user FOREIGN KEY (`账号`) REFERENCES `用户` (`账号`),
    CONSTRAINT fk_user_major_major FOREIGN KEY (`专业学历层次`, `专业代码`) REFERENCES `专业` (`学历层次`, `专业代码`)
) ENGINE=InnoDB;

DELIMITER $$

-- 从公文得到项目名称，再用职位的完整主键定位。
-- 锁定匹配的公文和职位，使检查与并发修改互斥。
CREATE PROCEDURE `检查职位公文`(
    IN document_url VARCHAR(2048) CHARACTER SET ascii COLLATE ascii_bin,
    IN agency_region VARCHAR(64),
    IN agency_name VARCHAR(128),
    IN job_code VARCHAR(32)
)
BEGIN
    DECLARE job_found BOOLEAN DEFAULT FALSE;
    DECLARE CONTINUE HANDLER FOR NOT FOUND SET job_found = FALSE;

    SELECT TRUE INTO job_found
    FROM `公文` AS d
    JOIN `职位` AS j ON j.`项目名称` = d.`项目名称`
    WHERE d.`URL` = document_url
      AND j.`主招录机关地区` = agency_region
      AND j.`主招录机关名称` = agency_name
      AND j.`职位代码` = job_code
    FOR SHARE;

    IF NOT job_found THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '公文所属项目下找不到该职位';
    END IF;
END$$

CREATE TRIGGER trg_job_document_insert BEFORE INSERT ON `职位公文`
FOR EACH ROW
    CALL `检查职位公文`(NEW.`URL`, NEW.`主招录机关地区`, NEW.`主招录机关名称`, NEW.`职位代码`)$$

CREATE TRIGGER trg_job_document_update BEFORE UPDATE ON `职位公文`
FOR EACH ROW
    CALL `检查职位公文`(NEW.`URL`, NEW.`主招录机关地区`, NEW.`主招录机关名称`, NEW.`职位代码`)$$

CREATE TRIGGER trg_document_project_update BEFORE UPDATE ON `公文`
FOR EACH ROW
BEGIN
    IF NEW.`项目名称` <> OLD.`项目名称` AND EXISTS (
        SELECT 1 FROM `职位公文` WHERE `URL` = OLD.`URL` FOR SHARE
    ) THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '公文仍关联职位，不能变更所属项目';
    END IF;
END$$

CREATE PROCEDURE `检查职位是否关联公文`(
    IN project_name VARCHAR(128),
    IN agency_region VARCHAR(64),
    IN agency_name VARCHAR(128),
    IN job_code VARCHAR(32)
)
BEGIN
    IF EXISTS (
        SELECT 1 FROM `职位公文` AS jd
        JOIN `公文` AS d ON d.`URL` = jd.`URL`
        WHERE d.`项目名称` = project_name
          AND jd.`主招录机关地区` = agency_region
          AND jd.`主招录机关名称` = agency_name
          AND jd.`职位代码` = job_code
        FOR SHARE
    ) THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '职位仍关联公文，不能删除或修改主键';
    END IF;
END$$

CREATE TRIGGER trg_job_delete BEFORE DELETE ON `职位`
FOR EACH ROW
    CALL `检查职位是否关联公文`(
        OLD.`项目名称`, OLD.`主招录机关地区`, OLD.`主招录机关名称`, OLD.`职位代码`
    )$$

CREATE TRIGGER trg_job_key_update BEFORE UPDATE ON `职位`
FOR EACH ROW
BEGIN
    IF NEW.`项目名称` <> OLD.`项目名称`
       OR NEW.`主招录机关地区` <> OLD.`主招录机关地区`
       OR NEW.`主招录机关名称` <> OLD.`主招录机关名称`
       OR NEW.`职位代码` <> OLD.`职位代码` THEN
        CALL `检查职位是否关联公文`(
            OLD.`项目名称`, OLD.`主招录机关地区`, OLD.`主招录机关名称`, OLD.`职位代码`
        );
    END IF;
END$$

DELIMITER ;
