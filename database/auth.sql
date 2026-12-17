USE `公务员报考_第8组_开发`;

CREATE TABLE IF NOT EXISTS `登录账号` (
    `账号` VARCHAR(64) CHARACTER SET ascii COLLATE ascii_bin PRIMARY KEY,
    `密码散列` VARBINARY(64) NOT NULL
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS `登录会话` (
    `令牌散列` BINARY(32) PRIMARY KEY,
    `账号` VARCHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    `到期时间` DATETIME NOT NULL,
    FOREIGN KEY (`账号`) REFERENCES `登录账号` (`账号`) ON DELETE CASCADE,
    INDEX (`到期时间`)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS `职位收藏` (
    `账号` VARCHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    `项目名称` VARCHAR(128) NOT NULL,
    `主招录机关地区` VARCHAR(64) NOT NULL,
    `主招录机关名称` VARCHAR(128) NOT NULL,
    `职位代码` VARCHAR(32) NOT NULL,
    PRIMARY KEY (`账号`, `项目名称`, `主招录机关地区`, `主招录机关名称`, `职位代码`),
    FOREIGN KEY (`账号`) REFERENCES `登录账号` (`账号`) ON DELETE CASCADE,
    FOREIGN KEY (`项目名称`, `主招录机关地区`, `主招录机关名称`, `职位代码`)
        REFERENCES `职位` (`项目名称`, `主招录机关地区`, `主招录机关名称`, `职位代码`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;
