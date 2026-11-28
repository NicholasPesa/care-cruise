-- Composite index to speed up sorting on the staff payment ledger page.
-- MySQL can scan the index backwards to retrieve the latest 300 payments.
CREATE INDEX `NTN_PAYMENT_DATE_IX` ON `NTN_PAYMENT` (`PAYMENT_DATE`, `PAYMENT_ID`);
