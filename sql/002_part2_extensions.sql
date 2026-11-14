-- Part II schema extensions. Versioned, additive, applied by cruise migration 0002.
-- The 18 submitted tables keep their names, columns and composite keys.
-- No DROP, no CREATE DATABASE, no USE.

-- 1. Booking ownership and idempotent creation on the submitted group table.
ALTER TABLE `NTN_GROUP`
  ADD COLUMN `OWNER_USER_ID` BIGINT NULL COMMENT 'Website account that owns this booking; NULL = historical/staff-only row',
  ADD COLUMN `BOOKING_REQUEST_ID` VARCHAR(64) NULL COMMENT 'Client request identifier that created the booking (duplicate-submission guard)',
  ADD COLUMN `CREATED_AT` DATETIME NULL COMMENT 'When the website created the booking; NULL for pre-website rows';
ALTER TABLE `NTN_GROUP`
  ADD CONSTRAINT `NTN_GROUP_OWNER_FK` FOREIGN KEY (`OWNER_USER_ID`) REFERENCES `accounts_user` (`id`),
  ADD CONSTRAINT `NTN_GROUP_REQUEST_UQ` UNIQUE (`BOOKING_REQUEST_ID`);

-- 2. Trip-specific stateroom rates (the business case says prices vary per trip).
CREATE TABLE `NTN_TRIP_ROOM_RATE` (
  `TRIP_ID` DECIMAL(6,0) NOT NULL COMMENT 'Trip the rate applies to',
  `STATEROOM_NUMBER` DECIMAL(4,0) NOT NULL COMMENT 'Stateroom the rate applies to',
  `PRICE_PER_NIGHT` DECIMAL(6,2) NOT NULL COMMENT 'Catalog price in USD per fare-paying passenger per night',
  PRIMARY KEY (`TRIP_ID`, `STATEROOM_NUMBER`),
  CONSTRAINT `NTN_TRR_TRIP_FK` FOREIGN KEY (`TRIP_ID`) REFERENCES `NTN_TRIP` (`TRIP_ID`),
  CONSTRAINT `NTN_TRR_STATEROOM_FK` FOREIGN KEY (`STATEROOM_NUMBER`) REFERENCES `NTN_STATEROOM` (`STATEROOM_NUMBER`),
  CONSTRAINT `C_TRR_PRICE_POSITIVE` CHECK (`PRICE_PER_NIGHT` > 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 3. A stateroom belongs to at most one group per trip.
ALTER TABLE `NTN_GROUP_STATEROOM`
  ADD CONSTRAINT `NTN_GRP_STRM_TRIP_ROOM_UQ` UNIQUE (`TRIP_ID`, `STATEROOM_NUMBER`);

-- 4. Passenger room assignment, bound to the group's booked room.
ALTER TABLE `NTN_PASSENGER`
  ADD COLUMN `STATEROOM_NUMBER` DECIMAL(4,0) NULL COMMENT 'Booked stateroom the passenger sleeps in; NULL only for historical rows';
ALTER TABLE `NTN_PASSENGER`
  ADD CONSTRAINT `NTN_PASSENGER_ROOM_FK` FOREIGN KEY (`GROUP_NUMBER`, `TRIP_ID`, `STATEROOM_NUMBER`)
    REFERENCES `NTN_GROUP_STATEROOM` (`GROUP_NUMBER`, `TRIP_ID`, `STATEROOM_NUMBER`);

-- 5. Package price snapshots so later catalog edits never rewrite a past bill.
ALTER TABLE `NTN_PASSENGER_PACKAGE`
  ADD COLUMN `UNIT_PRICE_AT_PURCHASE` DECIMAL(5,2) NULL COMMENT 'Package price copied at purchase time',
  ADD COLUMN `PRICE_BASIS_AT_PURCHASE` VARCHAR(10) NULL COMMENT 'PER_NIGHT or PER_TRIP copied at purchase time';

-- 6. Idempotent, attributable simulated payments.
ALTER TABLE `NTN_PAYMENT`
  ADD COLUMN `REQUEST_ID` VARCHAR(64) NULL COMMENT 'Client request identifier (duplicate-submission guard)',
  ADD COLUMN `RECORDED_BY_USER_ID` BIGINT NULL COMMENT 'Account that recorded the simulated payment';
ALTER TABLE `NTN_PAYMENT`
  ADD CONSTRAINT `NTN_PAYMENT_REQUEST_UQ` UNIQUE (`REQUEST_ID`),
  ADD CONSTRAINT `NTN_PAYMENT_USER_FK` FOREIGN KEY (`RECORDED_BY_USER_ID`) REFERENCES `accounts_user` (`id`),
  ADD CONSTRAINT `C_PAYMENT_AMOUNT_POSITIVE` CHECK (`PAYMENT_AMOUNT` > 0);

-- 7. Technical operation ledger: one row per (actor, operation, request id).
CREATE TABLE `NTN_REQUEST_LOG` (
  `USER_ID` BIGINT NOT NULL COMMENT 'Account that issued the request',
  `OPERATION` VARCHAR(30) NOT NULL COMMENT 'Operation name such as CREATE_BOOKING or RECORD_PAYMENT',
  `REQUEST_ID` VARCHAR(64) NOT NULL COMMENT 'Client-generated request identifier',
  `PAYLOAD_HASH` CHAR(64) NOT NULL COMMENT 'SHA-256 of the canonical request payload',
  `OUTCOME` VARCHAR(20) NOT NULL COMMENT 'COMPLETED or DELETED (tombstone after the created booking was removed)',
  `RESULT_REF` VARCHAR(100) NULL COMMENT 'Identifier of the created record, e.g. trip/group or payment id',
  `CREATED_AT` DATETIME NOT NULL,
  PRIMARY KEY (`USER_ID`, `OPERATION`, `REQUEST_ID`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 8. Singleton guard rows for serialising ship-schedule changes.
CREATE TABLE `NTN_APP_LOCK` (
  `LOCK_NAME` VARCHAR(30) NOT NULL COMMENT 'Named lock row, locked with SELECT ... FOR UPDATE',
  PRIMARY KEY (`LOCK_NAME`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
INSERT INTO `NTN_APP_LOCK` (`LOCK_NAME`) VALUES ('SHIP_SCHEDULE');

-- 9. Generated identifiers for the DECIMAL single-column keys (MySQL AUTO_INCREMENT needs integer types).
CREATE TABLE `NTN_ID_SEQUENCE` (
  `SEQ_NAME` VARCHAR(30) NOT NULL COMMENT 'PASSENGER_ID or PAYMENT_ID',
  `NEXT_VALUE` DECIMAL(10,0) NOT NULL COMMENT 'Next unused identifier; reserved under row lock',
  PRIMARY KEY (`SEQ_NAME`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
INSERT INTO `NTN_ID_SEQUENCE` (`SEQ_NAME`, `NEXT_VALUE`)
  SELECT 'PASSENGER_ID', COALESCE(MAX(`PASSENGER_ID`), 0) + 1 FROM `NTN_PASSENGER`;
INSERT INTO `NTN_ID_SEQUENCE` (`SEQ_NAME`, `NEXT_VALUE`)
  SELECT 'PAYMENT_ID', COALESCE(MAX(`PAYMENT_ID`), 0) + 1 FROM `NTN_PAYMENT`;

-- 10. Indexes supporting the booking lookups and the six analyses.
CREATE INDEX `NTN_GROUP_OWNER_IX` ON `NTN_GROUP` (`OWNER_USER_ID`);
CREATE INDEX `NTN_PASSENGER_GROUP_IX` ON `NTN_PASSENGER` (`TRIP_ID`, `GROUP_NUMBER`);
CREATE INDEX `NTN_PAYMENT_GROUP_IX` ON `NTN_PAYMENT` (`TRIP_ID`, `GROUP_NUMBER`);
