import sqlite3, json, re, pathlib, hashlib

BASE_DIR = pathlib.Path(__file__).resolve().parent
DDL = (BASE_DIR.parents[1] / 'database' / 'schema' / 'Project_Bloom_DB_Schema_2_6_Draft_0_6.sql').read_text()
HASH = hashlib.sha256(b'{}').hexdigest()
NOW = 1_800_000_000_000

def new_db(recursive_triggers=0):
    db = sqlite3.connect(':memory:')
    db.execute('PRAGMA foreign_keys=ON')
    db.execute(f'PRAGMA recursive_triggers={int(bool(recursive_triggers))}')
    db.executescript(DDL)
    db.execute("INSERT INTO UserProfile(id,displayName,createdAtUtc,updatedAtUtc) VALUES('u1','Tester',1,1)")
    db.execute("INSERT INTO Pet(id,profileId,name,appearanceConfigJson,createdAtUtc,updatedAtUtc) VALUES('pet1','u1','Bloom','{}',1,1)")
    db.execute("INSERT INTO DatabaseMetadata(singletonKey,databaseGeneration,schemaVersion,createdAtUtc) VALUES('database','gen1',26,1)")
    db.commit()
    return db

def add_catalog(db, item='item1', price=10, policy='allow_multiple'):
    db.execute("INSERT INTO CatalogItem(id,title,category,price,currency,availabilityStage,duplicatePolicy,contentConfigVersion) VALUES(?,?,?,?,?,'available',?,1)",
               (item, item, 'decor', price, 'bloom_coins', policy))

def add_coin_credit(db, amount=50, suffix='credit'):
    # RewardGrant first; the composite FK to the not-yet-inserted CT is deferred.
    db.execute("INSERT INTO RewardGrant(id,profileId,grantBatchId,sourceType,sourceId,componentKey,rewardType,amount,configIntegrityState,rewardConfigVersion,rewardConfigHash,idempotencyKey,status,resultType,currencyTransactionId,createdAtUtc) VALUES(?, 'u1',?,'starter_gift',?,'coins','coins',NULL,'valid',1,?,?,'granted','currency_transaction',?,?)",
               ('rg_'+suffix, 'batch_'+suffix, suffix, HASH, 'rgidem_'+suffix, 'ct_'+suffix, NOW))
    db.execute("INSERT INTO CurrencyTransaction(id,profileId,sourceType,sourceId,idempotencyKey,currency,amount,reasonCode,createdAtUtc,occurredAtUtc) VALUES(?, 'u1','reward',? ,?,'bloom_coins',?,'test_credit',?,?)",
               ('ct_'+suffix, suffix, 'idem_'+suffix, amount, NOW, NOW))

def add_request(db, req, item='item1', qty=2, unit=10):
    db.execute("INSERT INTO PurchaseRequest(id,profileId,catalogItemId,quantity,currency,unitPrice,totalPrice,requestFingerprint,status,createdAtUtc,updatedAtUtc) VALUES(?, 'u1',?,?,'bloom_coins',?,?,?,'pending',?,?)",
               (req, item, qty, unit, qty*unit, 'fp_'+req, NOW, NOW))

def insert_purchase_header(db, req, purchase='p1', tx='ctx1', policy='allow_multiple', item='item1', qty=2, unit=10):
    total=qty*unit
    db.execute("INSERT INTO CurrencyTransaction(id,profileId,sourceType,sourceId,idempotencyKey,currency,amount,reasonCode,createdAtUtc,occurredAtUtc) VALUES(?, 'u1','purchase',?,?,'bloom_coins',?,'purchase',?,?)",
               (tx,purchase,'idem_'+tx,-total,NOW,NOW))
    db.execute("INSERT INTO Purchase(id,profileId,purchaseRequestId,catalogItemId,quantity,unitPrice,totalPrice,currency,duplicatePolicyAtPurchase,createdAtUtc,currencyTransactionId,requestFingerprint) VALUES(?, 'u1',?,?,?,?,?,'bloom_coins',?,?,?,?)",
               (purchase,req,item,qty,unit,total,policy,NOW,tx,'fp_'+req))

def add_item(db, iid, tx='ctx1', item='item1', policy='allow_multiple', key=None):
    db.execute("INSERT INTO ItemInstance(id,profileId,catalogItemId,duplicatePolicyAtAcquisition,uniqueOwnershipKey,acquiredAtUtc,acquisitionTransactionId,state,createdAtUtc,updatedAtUtc) VALUES(?, 'u1',?,?,?, ?,?,'inventory',?,?)",
               (iid,item,policy,key,NOW,tx,NOW,NOW))

def test_purchase_complete_delivery():
    db=new_db(); add_catalog(db); add_coin_credit(db,50); add_request(db,'r1',qty=2)
    db.commit(); db.execute('BEGIN IMMEDIATE')
    insert_purchase_header(db,'r1',qty=2)
    add_item(db,'i1'); add_item(db,'i2')
    db.execute("UPDATE PurchaseRequest SET status='completed',updatedAtUtc=? WHERE id='r1'",(NOW+1,))
    db.commit()
    assert db.execute('select count(*) from Purchase').fetchone()[0]==1
    assert db.execute('select count(*) from CurrencyTransaction where sourceType=\'purchase\'').fetchone()[0]==1
    assert db.execute('select count(*) from ItemInstance where acquisitionTransactionId=\'ctx1\'').fetchone()[0]==2
    bal=db.execute("select sum(amount) from CurrencyTransaction where profileId='u1'").fetchone()[0]
    assert bal==30, bal
    return 'PASS: allow_multiple qty=2 => one Purchase, one CT, exactly two ItemInstance; balance=30'

def test_incomplete_delivery_blocked():
    db=new_db(); add_catalog(db); add_coin_credit(db,50); add_request(db,'r1',qty=2)
    db.commit(); db.execute('BEGIN IMMEDIATE'); insert_purchase_header(db,'r1',qty=2); add_item(db,'i1')
    try:
        db.execute("UPDATE PurchaseRequest SET status='completed',updatedAtUtc=? WHERE id='r1'",(NOW+1,))
    except sqlite3.IntegrityError as e:
        assert 'exact item delivery' in str(e), str(e)
    else: raise AssertionError('completed accepted with only 1 of 2 items')
    assert db.execute("select status from PurchaseRequest where id='r1'").fetchone()[0]=='pending'
    db.rollback()
    return 'PASS: completed rejected when delivered count < quantity'

def test_overdelivery_blocked():
    db=new_db(); add_catalog(db); add_coin_credit(db,100); add_request(db,'r1',qty=2)
    db.commit(); db.execute('BEGIN IMMEDIATE'); insert_purchase_header(db,'r1',qty=2); add_item(db,'i1'); add_item(db,'i2')
    try: add_item(db,'i3')
    except sqlite3.IntegrityError as e: assert 'does not match pending Purchase' in str(e)
    else: raise AssertionError('overdelivery accepted')
    db.rollback()
    return 'PASS: third ItemInstance rejected for quantity=2'

def test_insufficient_funds_atomic():
    db=new_db(); add_catalog(db,price=100); add_coin_credit(db,50); add_request(db,'r1',qty=1,unit=100)
    db.commit(); db.execute('BEGIN IMMEDIATE')
    try:
        insert_purchase_header(db,'r1',qty=1,unit=100)
    except sqlite3.IntegrityError as e:
        assert 'insufficient_bloom_coins' in str(e), str(e)
    else: raise AssertionError('overspend accepted')
    db.rollback()
    assert db.execute("select count(*) from Purchase").fetchone()[0]==0
    assert db.execute("select count(*) from CurrencyTransaction where sourceType='purchase'").fetchone()[0]==0
    assert db.execute("select count(*) from ItemInstance").fetchone()[0]==0
    assert db.execute("select sum(amount) from CurrencyTransaction where profileId='u1'").fetchone()[0]==50
    return 'PASS: insufficient balance rejects CT; no Purchase/CT/ItemInstance; balance unchanged'

def test_unique_policy_and_already_owned():
    db=new_db(); add_catalog(db,policy='unique'); add_coin_credit(db,100); add_request(db,'r1',qty=1)
    db.commit(); db.execute('BEGIN IMMEDIATE'); insert_purchase_header(db,'r1',qty=1,policy='unique'); add_item(db,'i1',policy='unique',key='item1')
    db.execute("UPDATE PurchaseRequest SET status='completed',updatedAtUtc=? WHERE id='r1'",(NOW+1,)); db.commit()
    add_request(db,'r2',qty=1)
    db.execute("UPDATE PurchaseRequest SET status='already_owned',updatedAtUtc=? WHERE id='r2'",(NOW+2,))
    assert db.execute("select count(*) from Purchase").fetchone()[0]==1
    assert db.execute("select sum(amount) from CurrencyTransaction where profileId='u1'").fetchone()[0]==90
    assert db.execute("select status from PurchaseRequest where id='r2'").fetchone()[0]=='already_owned'
    # Unique request with quantity 2 cannot create Purchase.
    add_request(db,'r3',qty=2)
    try: insert_purchase_header(db,'r3',purchase='p3',tx='ctx3',policy='unique',qty=2)
    except sqlite3.IntegrityError: pass
    else: raise AssertionError('unique qty=2 accepted')
    return 'PASS: unique qty=1; already_owned no new debit/purchase; unique qty=2 rejected'

def test_replace_and_pet_xp_projection():
    db=new_db(); add_coin_credit(db,50)
    try:
        db.execute("INSERT OR REPLACE INTO Pet(id,profileId,name,appearanceConfigJson,createdAtUtc,updatedAtUtc) VALUES('pet-other','u1','Reset','{}',2,2)")
    except sqlite3.IntegrityError as e: assert 'Pet already exists' in str(e)
    else: raise AssertionError('Pet REPLACE accepted')
    db.execute("INSERT INTO RewardGrant(id,profileId,grantBatchId,sourceType,sourceId,componentKey,rewardType,amount,configIntegrityState,rewardConfigVersion,rewardConfigHash,idempotencyKey,status,resultType,createdAtUtc) VALUES('xp1','u1','bxp','achievement','ach1','xp','xp',120,'valid',1,?,'xp-idem1','granted','xp_aggregate',?)",(HASH,NOW))
    assert db.execute("select experience from Pet where profileId='u1'").fetchone()[0]==120
    db.execute("UPDATE Pet SET level=3 WHERE profileId='u1'")
    try: db.execute("UPDATE Pet SET level=2 WHERE profileId='u1'")
    except sqlite3.IntegrityError as e: assert 'cannot decrease' in str(e)
    else: raise AssertionError('Pet.level downgrade accepted')
    try: db.execute("UPDATE Pet SET experience=0 WHERE profileId='u1'")
    except sqlite3.IntegrityError as e: assert 'derived XP cache' in str(e)
    else: raise AssertionError('direct Pet.experience edit accepted')
    db.execute("INSERT INTO SystemCorrection(id,profileId,correctionType,reasonCode,createdAtUtc) VALUES('scx1','u1','xp','test',?)",(NOW+1,))
    db.execute("INSERT INTO RewardGrant(id,profileId,grantBatchId,sourceType,sourceId,componentKey,rewardType,amount,configIntegrityState,rewardConfigVersion,rewardConfigHash,idempotencyKey,status,resultType,createdAtUtc) VALUES('xp2','u1','bxp2','system_correction','scx1','xp','xp',-50,'valid',1,?,'xp-idem2','granted','xp_aggregate',?)",(HASH,NOW+1))
    assert db.execute("select experience from Pet where profileId='u1'").fetchone()[0]==70
    db.execute("INSERT INTO SystemCorrection(id,profileId,correctionType,reasonCode,createdAtUtc) VALUES('scx2','u1','xp','test',?)",(NOW+2,))
    try:
        db.execute("INSERT INTO RewardGrant(id,profileId,grantBatchId,sourceType,sourceId,componentKey,rewardType,amount,configIntegrityState,rewardConfigVersion,rewardConfigHash,idempotencyKey,status,resultType,createdAtUtc) VALUES('xp3','u1','bxp3','system_correction','scx2','xp','xp',-100,'valid',1,?,'xp-idem3','granted','xp_aggregate',?)",(HASH,NOW+2))
    except sqlite3.IntegrityError as e: assert 'cannot make total XP negative' in str(e)
    else: raise AssertionError('negative XP total accepted')
    assert db.execute("select experience from Pet where profileId='u1'").fetchone()[0]==70
    return 'PASS: Pet REPLACE blocked; XP cache auto-projects 120 then 70; direct mutation and negative total rejected'

def test_placement_sync():
    db=new_db(); add_catalog(db); add_coin_credit(db,50); add_request(db,'r1',qty=1)
    db.commit(); db.execute('BEGIN IMMEDIATE'); insert_purchase_header(db,'r1',qty=1); add_item(db,'i1')
    db.execute("UPDATE PurchaseRequest SET status='completed',updatedAtUtc=? WHERE id='r1'",(NOW+1,)); db.commit()
    db.execute("INSERT INTO Location(id,profileId,locationDefinitionKey,type,titleSnapshot,isUnlocked,createdAtUtc,updatedAtUtc) VALUES('home','u1','home','home','Home',1,?,?)",(NOW,NOW))
    db.execute("INSERT INTO PlacedItem(id,profileId,itemInstanceId,locationId,positionX,positionY,placedAtUtc) VALUES('pi1','u1','i1','home',0.5,0.5,?)",(NOW+2,))
    assert db.execute("select state from ItemInstance where id='i1'").fetchone()[0]=='placed'
    try: db.execute("UPDATE ItemInstance SET state='inventory' WHERE id='i1'")
    except sqlite3.IntegrityError as e: assert 'must match PlacedItem' in str(e)
    else: raise AssertionError('direct placed->inventory while PlacedItem exists accepted')
    db.execute("UPDATE PlacedItem SET positionX=0.6 WHERE id='pi1'")
    db.execute("DELETE FROM PlacedItem WHERE id='pi1'")
    assert db.execute("select state from ItemInstance where id='i1'").fetchone()[0]=='inventory'
    try: db.execute("DELETE FROM ItemInstance WHERE id='i1'")
    except sqlite3.IntegrityError as e: assert 'requires matching active purge context' in str(e)
    else: raise AssertionError('acquired item was deletable while profile active')
    try: db.execute("UPDATE ItemInstance SET state='placed' WHERE id='i1'")
    except sqlite3.IntegrityError as e: assert 'must match PlacedItem' in str(e)
    else: raise AssertionError('manual placed state accepted')
    return 'PASS: placement inserts state=placed, manual desync blocked, delete returns inventory; direct placed blocked'


def test_append_only_replace_alternate_keys():
    for recursive in (0, 1):
        db=new_db(recursive); add_coin_credit(db,50); add_catalog(db); add_request(db,'r1',qty=1)
        db.execute("INSERT INTO ConsentHistory(id,profileId,purposeId,purposeVersion,documentId,documentVersion,documentHash,consentVersion,actorType,eventType,occurredAtUtc,source,locale) VALUES('consent1','u1','analytics',1,'privacy',1,'hash',1,'user','user_accept',?,'settings','en')",(NOW,))
        try:
            db.execute("INSERT OR REPLACE INTO CurrencyTransaction(id,profileId,sourceType,sourceId,idempotencyKey,currency,amount,reasonCode,createdAtUtc,occurredAtUtc) VALUES('ct-replace','u1','reward','other','idem_credit','bloom_coins',5,'bad',?,?)",(NOW,NOW))
        except sqlite3.IntegrityError as e: assert 'CurrencyTransaction append-only conflict' in str(e)
        else: raise AssertionError('CurrencyTransaction alternate-unique REPLACE accepted')
        try:
            db.execute("INSERT OR REPLACE INTO RewardGrant(id,profileId,grantBatchId,sourceType,sourceId,componentKey,rewardType,amount,configIntegrityState,rewardConfigVersion,rewardConfigHash,idempotencyKey,status,resultType,createdAtUtc) VALUES('rg-replace','u1','batch_credit','achievement','other','coins','xp',10,'valid',1,?,'rg-replace-idem','granted','xp_aggregate',?)",(HASH,NOW))
        except sqlite3.IntegrityError as e: assert 'RewardGrant append-only conflict' in str(e)
        else: raise AssertionError('RewardGrant alternate-unique REPLACE accepted')
        try:
            db.execute("INSERT OR REPLACE INTO PurchaseRequest(id,profileId,catalogItemId,quantity,currency,unitPrice,totalPrice,requestFingerprint,status,createdAtUtc,updatedAtUtc) VALUES('r1','u1','item1',1,'bloom_coins',10,10,'fp-r1','pending',?,?)",(NOW+1,NOW+1))
        except sqlite3.IntegrityError as e: assert 'PurchaseRequest already exists' in str(e)
        else: raise AssertionError('PurchaseRequest REPLACE accepted')
        try:
            db.execute("INSERT OR REPLACE INTO ConsentHistory(id,profileId,purposeId,purposeVersion,documentId,documentVersion,documentHash,consentVersion,actorType,eventType,occurredAtUtc,source,locale) VALUES('consent2','u1','analytics',1,'privacy2',2,'hash2',1,'user','user_withdraw',?,'settings','en')",(NOW+1,))
        except sqlite3.IntegrityError as e: assert 'ConsentHistory append-only conflict' in str(e)
        else: raise AssertionError('ConsentHistory partial unique REPLACE accepted')
        assert db.execute("select id from ConsentHistory where profileId='u1' and purposeId='analytics' and consentVersion=1 and actorType='user'").fetchone()[0]=='consent1'
        assert db.execute('PRAGMA recursive_triggers').fetchone()[0] == recursive
    return 'PASS: INSERT OR REPLACE blocked on alternate unique keys of CurrencyTransaction, RewardGrant, PurchaseRequest and ConsentHistory with recursive_triggers OFF and ON'

def test_profile_id_immutable():
    db=new_db()
    db.execute("INSERT INTO UserProfile(id,displayName,createdAtUtc,updatedAtUtc) VALUES('u2','Tester2',1,1)")
    db.execute("INSERT INTO MoodEntry(id,profileId,mood,createdAtUtc,localDate) VALUES('m1','u1','calm',?, '2026-12-28')",(NOW,))
    try: db.execute("UPDATE MoodEntry SET profileId='u2' WHERE id='m1'")
    except sqlite3.IntegrityError as e: assert 'profileId is immutable' in str(e)
    else: raise AssertionError('MoodEntry reassignment accepted')
    return 'PASS: MoodEntry profileId reassignment rejected'



def test_coin_reward_bidirectional_link():
    db=new_db(); db.commit(); db.execute('BEGIN IMMEDIATE')
    add_coin_credit(db,25,'two_way')
    db.commit()
    assert db.execute("select count(*) from RewardGrant where currencyTransactionId='ct_two_way'").fetchone()[0]==1
    assert db.execute("select count(*) from CurrencyTransaction where id='ct_two_way'").fetchone()[0]==1

    db2=new_db(); db2.commit(); db2.execute('BEGIN IMMEDIATE')
    try:
        db2.execute("INSERT INTO CurrencyTransaction(id,profileId,sourceType,sourceId,idempotencyKey,currency,amount,reasonCode,createdAtUtc,occurredAtUtc) VALUES('ct_orphan','u1','reward','missing','idem-orphan','bloom_coins',10,'orphan',?,?)",(NOW,NOW))
    except sqlite3.IntegrityError as e: assert 'requires matching RewardGrant' in str(e)
    else: raise AssertionError('reward CT without RewardGrant accepted')
    db2.rollback()

    db3=new_db(); db3.commit(); db3.execute('BEGIN IMMEDIATE')
    db3.execute("INSERT INTO RewardGrant(id,profileId,grantBatchId,sourceType,sourceId,componentKey,rewardType,amount,configIntegrityState,rewardConfigVersion,rewardConfigHash,idempotencyKey,status,resultType,currencyTransactionId,createdAtUtc) VALUES('rg_orphan','u1','batch_orphan','starter_gift','orphan','coins','coins',NULL,'valid',1,?,'rgidem-orphan','granted','currency_transaction','ct_missing',?)",(HASH,NOW))
    try: db3.commit()
    except sqlite3.IntegrityError as e:
        assert 'FOREIGN KEY constraint failed' in str(e)
        db3.rollback()
    else: raise AssertionError('coin RewardGrant without CT committed')
    assert db3.execute("select count(*) from RewardGrant where id='rg_orphan'").fetchone()[0]==0

    db4=new_db(); db4.execute("INSERT INTO SystemCorrection(id,profileId,correctionType,reasonCode,createdAtUtc) VALUES('sc_coin','u1','coins','test',?)",(NOW,)); db4.commit(); db4.execute('BEGIN IMMEDIATE')
    db4.execute("INSERT INTO CurrencyTransaction(id,profileId,sourceType,sourceId,idempotencyKey,currency,amount,reasonCode,createdAtUtc,occurredAtUtc) VALUES('ct_sys','u1','system_correction','sc_coin','idem-sys','bloom_coins',5,'correction',?,?)",(NOW,NOW))
    db4.commit()
    assert db4.execute("select count(*) from RewardGrant where currencyTransactionId='ct_sys'").fetchone()[0]==0
    return 'PASS: coin RewardGrant↔CT enforced both ways; orphan CT and orphan RewardGrant rejected; system correction CT requires no RewardGrant'

def test_profile_purge_context():
    db=new_db(); add_coin_credit(db,50)
    try: db.execute("DELETE FROM DatabaseMetadata WHERE singletonKey='database'")
    except sqlite3.IntegrityError as e: assert 'cannot be deleted' in str(e)
    else: raise AssertionError('DatabaseMetadata delete accepted')
    try:
        db.execute("INSERT OR REPLACE INTO DatabaseMetadata(singletonKey,databaseGeneration,schemaVersion,createdAtUtc,activePurgeId,purgeProfileId,purgeStartedAtUtc,purgeDatabaseGeneration) VALUES('database','gen1',26,1,'fake','u1',?, 'gen1')",(NOW,))
    except sqlite3.IntegrityError as e: assert 'bootstrapped once' in str(e)
    else: raise AssertionError('DatabaseMetadata REPLACE opened purge context')
    try: db.execute("DELETE FROM RewardGrant WHERE id='rg_credit'")
    except sqlite3.IntegrityError as e: assert 'matching active purge context' in str(e)
    else: raise AssertionError('ledger delete allowed outside purge')
    try:
        db.execute("UPDATE DatabaseMetadata SET activePurgeId='pg1',purgeProfileId='u1',purgeStartedAtUtc=?,purgeDatabaseGeneration='gen1' WHERE singletonKey='database'",(NOW,))
    except sqlite3.IntegrityError as e: assert 'Invalid DatabaseMetadata purge context' in str(e)
    else: raise AssertionError('purge context opened while profile active')
    db.execute("UPDATE UserProfile SET deletionState='deleting',deletionStartedAtUtc=?,deletionReason='user_requested' WHERE id='u1'",(NOW,))
    db.execute("UPDATE DatabaseMetadata SET activePurgeId='pg1',purgeProfileId='u1',purgeStartedAtUtc=?,purgeDatabaseGeneration='gen1' WHERE singletonKey='database'",(NOW,))
    db.execute("DELETE FROM RewardGrant WHERE profileId='u1'")
    db.execute("DELETE FROM CurrencyTransaction WHERE profileId='u1'")
    db.execute("DELETE FROM Pet WHERE profileId='u1'")
    db.execute("DELETE FROM UserProfile WHERE id='u1'")
    try:
        db.execute("UPDATE DatabaseMetadata SET activePurgeId=NULL,purgeProfileId=NULL,purgeStartedAtUtc=NULL,purgeDatabaseGeneration=NULL WHERE singletonKey='database'")
    except sqlite3.IntegrityError as e: raise AssertionError(f'valid purge context could not be cleared: {e}')
    assert db.execute("select count(*) from UserProfile where id='u1'").fetchone()[0]==0
    assert db.execute("select activePurgeId from DatabaseMetadata").fetchone()[0] is None
    assert db.execute('PRAGMA foreign_key_check').fetchall()==[]
    return 'PASS: append-only delete blocked outside purge; context start requires deleting profile; exact-profile purge/context clear succeeds; FK check clean'

def test_append_only_unique_guard_coverage():
    db=new_db()
    targets=['CurrencyTransaction','RewardGrant','Purchase','GoalCompletion','SystemCorrection','ConsentHistory','HabitScheduleHistory','PurchaseRequest','Pet','CompletionTimeEvidence','CompletionRewardDecision']
    missing=[]
    for table in targets:
        triggers=[sql for (sql,) in db.execute("SELECT sql FROM sqlite_master WHERE type='trigger' AND tbl_name=? AND name LIKE '%no_replace%'",(table,)) if sql]
        if not triggers:
            missing.append(f'{table}: no no_replace trigger')
            continue
        for seq, index_name, unique_flag, origin, partial_flag in db.execute(f'PRAGMA index_list("{table}")'):
            if not unique_flag:
                continue
            columns=[row[2] for row in db.execute(f'PRAGMA index_info("{index_name}")')]
            # Index columns may be literals in the partial-index predicate (e.g. actorType='user').
            if not any(all(re.search(rf'\b{re.escape(col)}\b', sql, re.I) for col in columns) for sql in triggers):
                missing.append(f'{table}.{index_name}({columns})')
    for table in ['CurrencyTransaction','RewardGrant','Purchase','GoalCompletion','SystemCorrection','ConsentHistory','HabitScheduleHistory','CompletionRewardDecision']:
        names={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='trigger' AND tbl_name=?",(table,))}
        if not any('no_update' in name for name in names): missing.append(f'{table}: no update guard')
        if not any('no_delete' in name for name in names): missing.append(f'{table}: no delete guard')
    assert not missing, missing
    return 'PASS: no_replace trigger coverage matches every UNIQUE index on 11 protected tables; append-only UPDATE/DELETE guards present on 8 immutable journals'

def test_profile_ownership_trigger_coverage():
    db=new_db()
    profile_tables=[]
    missing=[]
    for (table,) in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"):
        columns=[row[1] for row in db.execute(f'PRAGMA table_info("{table}")')]
        if 'profileId' not in columns:
            continue
        profile_tables.append(table)
        triggers=db.execute("SELECT sql FROM sqlite_master WHERE type='trigger' AND tbl_name=?",(table,)).fetchall()
        found=any(sql and 'BEFORE UPDATE OF profileId' in sql and 'NEW.profileId IS NOT OLD.profileId' in sql and "RAISE(ABORT,'profileId is immutable')" in sql for (sql,) in triggers)
        if not found: missing.append(table)
    assert len(profile_tables)==30, (len(profile_tables),profile_tables)
    assert not missing, missing
    return 'PASS: schema-driven inventory confirms immutable profileId trigger on all 30 profile-owned tables; MoodEntry runtime mutation separately exercised'


def test_full_profile_purge_isolation_and_restart():
    import tempfile, os
    fd, path = tempfile.mkstemp(prefix='bloom_purge_', suffix='.sqlite'); os.close(fd)
    db = None
    try:
        db=sqlite3.connect(path); db.execute('PRAGMA foreign_keys=ON'); db.executescript(DDL)
        db.execute("INSERT INTO UserProfile(id,displayName,createdAtUtc,updatedAtUtc) VALUES('u1','Target',1,1)")
        db.execute("INSERT INTO Pet(id,profileId,name,appearanceConfigJson,createdAtUtc,updatedAtUtc) VALUES('pet1','u1','Bloom','{}',1,1)")
        db.execute("INSERT INTO Habit(id,profileId,title,createdAtUtc,updatedAtUtc) VALUES('h1','u1','Read',1,1)")
        legacy_payload='{"legacy":true}'
        import hashlib
        digest=hashlib.sha256(legacy_payload.encode()).hexdigest()
        empty_plan='[{"componentKey":"coins","dependencyClass":"DAY","rewardType":"coins"}]'; plan_hash=hashlib.sha256(empty_plan.encode()).hexdigest()
        db.execute("""INSERT INTO CompletionTimeEvidence(
          id,profileId,eventType,targetEntityId,clientActionId,trustStateAtCapture,evidenceQuality,resolutionStatus,
          observedWallTimeMs,elapsedRealtimeMs,timezoneSnapshot,sourcePayloadJson,sourcePayloadHash,rewardPlanSnapshotJson,rewardPlanHash)
          VALUES('ev1','u1','habit_completion','h1','action1','BOOT_UNVERIFIED','UNVERIFIED_BOOT','unverifiable',?,0,'Etc/UTC',?,?,?,?)""",
          (NOW,legacy_payload,digest,empty_plan,plan_hash))
        db.execute("""INSERT INTO CompletionRewardDecision(
          id,profileId,evidenceId,componentKey,dependencyClass,decisionStatus,reasonCode,componentSnapshotJson,componentHash)
          VALUES('rd1','u1','ev1','coins','DAY','unverifiable','time_unverified','{}',?)""",(hashlib.sha256(b'{}').hexdigest(),))
        db.execute("INSERT INTO UserProfile(id,displayName,createdAtUtc,updatedAtUtc) VALUES('u2','Keep',1,1)")
        db.execute("INSERT INTO Pet(id,profileId,name,appearanceConfigJson,createdAtUtc,updatedAtUtc) VALUES('pet2','u2','Other','{}',1,1)")
        db.execute("INSERT INTO DatabaseMetadata(singletonKey,databaseGeneration,schemaVersion,createdAtUtc) VALUES('database','gen1',26,1)")
        add_catalog(db, item='purge_item', price=10, policy='allow_multiple')
        db.commit()
        db.execute('BEGIN IMMEDIATE')
        db.execute("INSERT INTO RewardGrant(id,profileId,grantBatchId,sourceType,sourceId,componentKey,rewardType,amount,configIntegrityState,rewardConfigVersion,rewardConfigHash,idempotencyKey,status,resultType,currencyTransactionId,createdAtUtc) VALUES('rg1','u1','batch1','starter_gift','gift1','coins','coins',NULL,'valid',1,?,'rgidem1','granted','currency_transaction','ct1',?)",(HASH,NOW))
        db.execute("INSERT INTO CurrencyTransaction(id,profileId,sourceType,sourceId,idempotencyKey,currency,amount,reasonCode,createdAtUtc,occurredAtUtc) VALUES('ct1','u1','reward','gift1','ctidem1','bloom_coins',50,'gift',?,?)",(NOW,NOW))
        db.execute("INSERT INTO PurchaseRequest(id,profileId,catalogItemId,quantity,currency,unitPrice,totalPrice,requestFingerprint,status,createdAtUtc,updatedAtUtc) VALUES('req1','u1','purge_item',1,'bloom_coins',10,10,'fp1','pending',?,?)",(NOW,NOW))
        db.execute("INSERT INTO CurrencyTransaction(id,profileId,sourceType,sourceId,idempotencyKey,currency,amount,reasonCode,createdAtUtc,occurredAtUtc) VALUES('ct2','u1','purchase','pur1','ctidem2','bloom_coins',-10,'purchase',?,?)",(NOW+1,NOW+1))
        db.execute("INSERT INTO Purchase(id,profileId,purchaseRequestId,catalogItemId,quantity,unitPrice,totalPrice,currency,duplicatePolicyAtPurchase,createdAtUtc,currencyTransactionId,requestFingerprint) VALUES('pur1','u1','req1','purge_item',1,10,10,'bloom_coins','allow_multiple',?,'ct2','fp1')",(NOW+1,))
        db.execute("INSERT INTO ItemInstance(id,profileId,catalogItemId,duplicatePolicyAtAcquisition,acquiredAtUtc,acquisitionTransactionId,state,createdAtUtc,updatedAtUtc) VALUES('ii1','u1','purge_item','allow_multiple',?,'ct2','inventory',?,?)",(NOW+1,NOW+1,NOW+1))
        db.execute("INSERT INTO Location(id,profileId,locationDefinitionKey,type,titleSnapshot,isUnlocked,createdAtUtc,updatedAtUtc) VALUES('loc1','u1','home','home','Home',1,?,?)",(NOW,NOW))
        db.execute("INSERT INTO PlacedItem(id,profileId,itemInstanceId,locationId,positionX,positionY,placedAtUtc) VALUES('pl1','u1','ii1','loc1',0.5,0.5,?)",(NOW+2,))
        db.commit()

        def start(pid, pg):
            db.execute("UPDATE UserProfile SET deletionState='deleting',deletionStartedAtUtc=?,deletionReason='user_requested' WHERE id=?",(NOW,pid))
            db.execute("UPDATE DatabaseMetadata SET activePurgeId=?,purgeProfileId=?,purgeStartedAtUtc=?,purgeDatabaseGeneration=databaseGeneration WHERE singletonKey='database'",(pg,pid,NOW))

        # Simulated crash: uncommitted deletes and purge state must roll back on reopen.
        db.execute('BEGIN IMMEDIATE'); start('u1','purge-crash')
        db.execute("DELETE FROM PlacedItem WHERE profileId='u1'"); db.execute("DELETE FROM ItemInstance WHERE profileId='u1'")
        db.close(); db=None
        db=sqlite3.connect(path); db.execute('PRAGMA foreign_keys=ON')
        assert db.execute("SELECT deletionState FROM UserProfile WHERE id='u1'").fetchone()[0]=='active'
        assert db.execute("SELECT count(*) FROM PlacedItem WHERE profileId='u1'").fetchone()[0]==1
        assert db.execute("SELECT count(*) FROM ItemInstance WHERE profileId='u1'").fetchone()[0]==1
        assert db.execute("SELECT activePurgeId FROM DatabaseMetadata").fetchone()[0] is None

        order=['PlacedItem','ItemInstance','CompletionRewardDecision','Purchase','RewardGrant','CurrencyTransaction','TaskCompletion','GoalCompletion','HabitCompletion','CompletionTimeEvidence','HabitScheduleHistory','ActivityRecord','DataSourcePermission','UserAchievement','PurchaseRequest','TimezoneTransition','Habit','Task','Goal','ActivitySource','DailyActivity','SystemCorrection','Location','MoodEntry','OnboardingStep','UserConsent','ConsentHistory','BackupManifest','IntegrityFinding','Pet']
        db.execute('BEGIN IMMEDIATE'); start('u1','purge-final')
        for table in order: db.execute(f'DELETE FROM "{table}" WHERE profileId=?',('u1',))
        db.execute("DELETE FROM UserProfile WHERE id='u1'")
        db.execute("UPDATE DatabaseMetadata SET activePurgeId=NULL,purgeProfileId=NULL,purgeStartedAtUtc=NULL,purgeDatabaseGeneration=NULL WHERE singletonKey='database'")
        db.commit(); db.close(); db=None
        db=sqlite3.connect(path); db.execute('PRAGMA foreign_keys=ON')
        assert db.execute("SELECT count(*) FROM UserProfile WHERE id='u1'").fetchone()[0]==0
        assert db.execute("SELECT count(*) FROM UserProfile WHERE id='u2'").fetchone()[0]==1
        assert db.execute("SELECT name FROM Pet WHERE profileId='u2'").fetchone()[0]=='Other'
        assert db.execute("SELECT count(*) FROM CatalogItem WHERE id='purge_item'").fetchone()[0]==1
        assert db.execute('PRAGMA foreign_key_check').fetchall()==[]
        profile_tables=[]
        for (table_name,) in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall():
            if 'profileId' in [c[1] for c in db.execute(f'PRAGMA table_info("{table_name}")')]: profile_tables.append(table_name)
        assert len(profile_tables)==30
        for table in profile_tables: assert db.execute(f'SELECT count(*) FROM "{table}" WHERE profileId=?',('u1',)).fetchone()[0]==0, table
        return 'PASS: full 30-table purge order; seeded economy/placement FK chain deleted; crash before commit rolls back on reopen; committed purge survives reopen; second profile and global catalog remain; FK check clean'
    finally:
        if db is not None: db.close()
        try: os.unlink(path)
        except FileNotFoundError: pass

def validate_schema():
    db=sqlite3.connect(':memory:')
    db.executescript(DDL)
    counts={t:db.execute('select count(*) from sqlite_master where type=?',(t,)).fetchone()[0] for t in ('table','index','trigger')}
    assert counts == {'table':34,'index':112,'trigger':189}, counts
    assert db.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
    assert db.execute('PRAGMA foreign_key_check').fetchall()==[]
    assert db.execute('PRAGMA user_version').fetchone()[0]==26
    return f'PASS: full DDL; counts={counts}; integrity_check=ok; foreign_key_check=empty; user_version=26'

tests=[test_purchase_complete_delivery,test_incomplete_delivery_blocked,test_overdelivery_blocked,test_insufficient_funds_atomic,test_unique_policy_and_already_owned,test_replace_and_pet_xp_projection,test_placement_sync,test_append_only_replace_alternate_keys,test_profile_id_immutable,test_profile_ownership_trigger_coverage,test_append_only_unique_guard_coverage,test_profile_purge_context,test_coin_reward_bidirectional_link,test_full_profile_purge_isolation_and_restart]
results=[validate_schema()]
for t in tests:
    results.append(t())
print('\n'.join(results))
print('ALL',len(results)-1,'DOMAIN TESTS PASSED; DDL smoke check also passed')
