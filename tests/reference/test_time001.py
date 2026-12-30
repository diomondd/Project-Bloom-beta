"""TIME-001 temporal evidence and reward-decision regression tests.

Uses the canonical Draft 0.6 SQLite DDL as a local reference harness only.
This does not execute Drift, SQLCipher, Android Keystore or Android clocks.
"""
from pathlib import Path
import hashlib
import json
import sqlite3

ROOT = Path(__file__).resolve().parents[2]
DDL = (ROOT / 'database/schema/Project_Bloom_DB_Schema_2_6_Draft_0_6.sql').read_text(encoding='utf-8')
NOW = 1_798_500_000_000
HASH = hashlib.sha256(b'{}').hexdigest()
EMPTY_HASH = hashlib.sha256(b'[]').hexdigest()


def digest(value: str) -> str:
    return hashlib.sha256(value.encode('utf-8')).hexdigest()


def make_db(recursive_triggers=0):
    db = sqlite3.connect(':memory:')
    db.execute('PRAGMA foreign_keys=ON')
    db.execute(f'PRAGMA recursive_triggers={int(bool(recursive_triggers))}')
    db.executescript(DDL)
    db.execute("INSERT INTO UserProfile(id,displayName,createdAtUtc,updatedAtUtc) VALUES('u1','Tester',1,1)")
    db.execute("INSERT INTO Pet(id,profileId,name,appearanceConfigJson,createdAtUtc,updatedAtUtc) VALUES('p1','u1','Bloom','{}',1,1)")
    db.execute("INSERT INTO DatabaseMetadata(singletonKey,databaseGeneration,schemaVersion,createdAtUtc) VALUES('database','gen1',26,1)")
    db.execute("INSERT INTO Habit(id,profileId,title,createdAtUtc,updatedAtUtc) VALUES('h1','u1','Read',1,1)")
    db.execute("""INSERT INTO HabitScheduleHistory(
      id,profileId,habitId,scheduleVersion,timezoneId,scheduleType,weekdaysMask,effectiveFromUtc,historyQuality,createdAtUtc)
      VALUES('hs1','u1','h1',1,'Europe/Warsaw','daily',127,1,'native',1)""")
    db.execute("INSERT INTO Task(id,profileId,title,createdAtUtc,updatedAtUtc) VALUES('t1','u1','Water plants',1,1)")
    db.execute("""INSERT INTO Goal(
      id,profileId,title,goalType,periodType,targetValue,startAtUtc,progressRuleJson,progressRuleHash,createdAtUtc,updatedAtUtc)
      VALUES('g1','u1','Read 5 days','habit_count','week',5,1,'{}',?,1,1)""", (HASH,))
    db.commit()
    return db


def insert_evidence(db, evidence_id='ev1', event_type='habit_completion', target='h1',
                    quality='TRUSTED_ANCHOR_CHAIN', status='pending', trust='TRUSTED',
                    resolved=NOW, action='act1'):
    source_payload = json.dumps({'target': target, 'test': True}, sort_keys=True, separators=(',', ':'))
    reward_plan = json.dumps([{'componentKey':'xp','dependencyClass':'NONE','rewardType':'xp','amount':5},
                             {'componentKey':'coins','dependencyClass':'DAY','rewardType':'coins','amount':None}], separators=(',', ':'))
    trusted = quality in ('TRUSTED_ANCHOR_CHAIN', 'BOOT_STABILITY_ASSUMED')
    db.execute("""INSERT INTO CompletionTimeEvidence(
      id,profileId,eventType,targetEntityId,clientActionId,trustStateAtCapture,evidenceQuality,resolutionStatus,
      observedWallTimeMs,elapsedRealtimeMs,bootCount,bootSessionId,anchorRevision,timezoneSnapshot,
      observedUtcOffsetSeconds,resolvedUtcMs,resolvedUtcOffsetSeconds,sourcePayloadJson,sourcePayloadHash,
      rewardPlanSnapshotJson,rewardPlanHash)
      VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
      (evidence_id,'u1',event_type,target,action,trust,quality,status,NOW,3600000,
       33 if trusted else 34, 'boot-session-33' if trusted else 'boot-session-34',
       7 if trusted else None, 'Europe/Warsaw', 3600 if trusted else None,
       resolved if trusted else None, 3600 if trusted and resolved is not None else None,
       source_payload,digest(source_payload),reward_plan,digest(reward_plan)))


def insert_habit_completion(db, completion_id, local_date='2026-12-29'):
    db.execute("""INSERT INTO HabitCompletion(
      id,profileId,habitId,occurrenceKey,localDate,occurredAtUtc,completedAtUtc,timezoneSnapshot,
      dayKey,periodKey,scheduleVersion,scheduleVersionQuality,status,createdAtUtc,updatedAtUtc)
      VALUES(?,?,?,?,?,?,?,?,?,?,1,'native','completed',?,?)""",
      (completion_id,'u1','h1',local_date,local_date,NOW,NOW,'Europe/Warsaw',local_date,'2026-W53',NOW,NOW))



def test_boot_stability_assumed_quality_is_distinct_and_non_backfilling():
    db = make_db()
    insert_evidence(db, 'ev-assumed', quality='BOOT_STABILITY_ASSUMED', status='pending',
                    trust='TRUSTED', resolved=NOW, action='act-assumed')
    insert_habit_completion(db, 'ev-assumed')
    assert db.execute("SELECT resolutionStatus FROM CompletionTimeEvidence WHERE id='ev-assumed'").fetchone()[0] == 'materialized'

    # The root remains BOOT_STABILITY_ASSUMED even after a later wall-clock anomaly.
    db_anomaly = make_db()
    insert_evidence(db_anomaly, 'ev-assumed-anomaly', quality='BOOT_STABILITY_ASSUMED',
                    status='pending', trust='TIME_ANOMALY', resolved=NOW, action='act-assumed-anomaly')
    insert_habit_completion(db_anomaly, 'ev-assumed-anomaly')
    assert db_anomaly.execute("SELECT evidenceQuality,trustStateAtCapture FROM CompletionTimeEvidence WHERE id='ev-assumed-anomaly'").fetchone() == ('BOOT_STABILITY_ASSUMED','TIME_ANOMALY')

    db2 = make_db()
    insert_evidence(db2, 'ev-boundary', quality='BOOT_STABILITY_ASSUMED', status='unverifiable',
                    trust='TRUSTED', resolved=None, action='act-boundary')
    assert db2.execute("SELECT resolvedUtcMs FROM CompletionTimeEvidence WHERE id='ev-boundary'").fetchone()[0] is None
    db2.execute("""INSERT INTO CompletionRewardDecision(
      id,profileId,evidenceId,componentKey,dependencyClass,decisionStatus,reasonCode,componentSnapshotJson,componentHash)
      VALUES('rd-boundary','u1','ev-boundary','coins','DAY','unverifiable','boot_window_boundary','{}',?)""", (HASH,))
    try:
        insert_habit_completion(db2, 'ev-boundary')
    except sqlite3.IntegrityError:
        pass
    else:
        raise AssertionError('canonical completion accepted from an assumed but unresolved boundary event')
    return 'PASS: BOOT_STABILITY_ASSUMED remains distinct across later anomaly; post-window events materialize, boundary event is not backfilled'


def test_unverified_boot_after_anomaly_retains_anomaly_state():
    db = make_db()
    insert_evidence(db, 'ev-anomaly-boot', quality='UNVERIFIED_BOOT', status='unverifiable',
                    trust='TIME_ANOMALY', resolved=None, action='act-anomaly-boot')
    row = db.execute("SELECT evidenceQuality,trustStateAtCapture,resolvedUtcMs FROM CompletionTimeEvidence WHERE id='ev-anomaly-boot'").fetchone()
    assert row == ('UNVERIFIED_BOOT', 'TIME_ANOMALY', None), row
    return 'PASS: reboot after TIME_ANOMALY can retain anomaly trust state while marking boot evidence unverifiable'


def test_schema_version_and_fk_integrity():
    db=make_db()
    counts={t:db.execute("SELECT count(*) FROM sqlite_master WHERE type=?",(t,)).fetchone()[0]
            for t in ('table','index','trigger')}
    assert counts == {'table':34,'index':112,'trigger':189}, counts
    assert db.execute('PRAGMA user_version').fetchone()[0]==26
    assert db.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
    assert db.execute('PRAGMA foreign_key_check').fetchall()==[]
    return f'PASS: Draft 0.6 DDL counts={counts}; integrity/FK clean; user_version=26'


def test_trusted_habit_evidence_materializes_atomically():
    db=make_db(); db.execute('BEGIN IMMEDIATE')
    insert_evidence(db)
    assert db.execute("SELECT resolutionStatus FROM CompletionTimeEvidence WHERE id='ev1'").fetchone()[0]=='pending'
    insert_habit_completion(db,'ev1')
    assert db.execute("SELECT resolutionStatus FROM CompletionTimeEvidence WHERE id='ev1'").fetchone()[0]=='materialized'
    db.commit()
    assert db.execute("SELECT count(*) FROM HabitCompletion WHERE id='ev1'").fetchone()[0]==1
    assert db.execute('PRAGMA foreign_key_check').fetchall()==[]
    return 'PASS: trusted evidence + canonical HabitCompletion materialize in one transaction; trigger consumes evidence'


def test_unverified_capture_never_occupies_local_date():
    db=make_db()
    insert_evidence(db,'ev-unverified',quality='UNVERIFIED_BOOT',status='unverifiable',trust='BOOT_UNVERIFIED',resolved=None,action='act-unverified')
    assert db.execute("SELECT count(*) FROM HabitCompletion WHERE habitId='h1' AND occurrenceKey='2026-12-29'").fetchone()[0]==0
    try:
        insert_habit_completion(db,'ev-unverified')
    except sqlite3.IntegrityError as e:
        assert 'TIME-001 evidence' in str(e), str(e)
    else:
        raise AssertionError('canonical completion accepted from unverified evidence')
    db.rollback()
    # A later independently verified action can claim the same local occurrence.
    insert_evidence(db,'ev-verified',quality='TRUSTED_ANCHOR_CHAIN',status='pending',trust='TRUSTED',resolved=NOW,action='act-verified')
    insert_habit_completion(db,'ev-verified')
    db.commit()
    assert db.execute("SELECT count(*) FROM HabitCompletion WHERE habitId='h1' AND occurrenceKey='2026-12-29'").fetchone()[0]==1
    assert db.execute("SELECT resolutionStatus FROM CompletionTimeEvidence WHERE id='ev-verified'").fetchone()[0]=='materialized'
    return 'PASS: unverified action is retained without claiming occurrenceKey; a later verified completion can materialize'


def test_canonical_completion_without_evidence_rejected():
    db=make_db()
    try:
        insert_habit_completion(db,'no-evidence')
    except sqlite3.IntegrityError as e:
        assert 'TIME-001 evidence' in str(e), str(e)
    else:
        raise AssertionError('canonical completion without evidence accepted')
    return 'PASS: canonical completion requires matching evidence and target ID'


def test_task_and_goal_completion_guards():
    db=make_db()
    insert_evidence(db,'ev-task','task_completion','t1',action='act-task')
    db.execute("""INSERT INTO TaskCompletion(id,profileId,taskId,status,completedAtUtc,localDate,dayKey,timezoneSnapshot,createdAtUtc,updatedAtUtc)
      VALUES('ev-task','u1','t1','completed',?, '2026-12-29','2026-12-29','Europe/Warsaw',?,?)""",(NOW,NOW,NOW))
    assert db.execute("SELECT resolutionStatus FROM CompletionTimeEvidence WHERE id='ev-task'").fetchone()[0]=='materialized'
    insert_evidence(db,'ev-goal','goal_completion','g1',action='act-goal')
    db.execute("""INSERT INTO GoalCompletion(
      id,profileId,goalId,periodKey,targetValueSnapshot,achievedProgressSnapshot,periodTypeSnapshot,
      periodStartAtUtcSnapshot,periodEndAtUtcSnapshot,timezoneSnapshot,progressRuleJsonSnapshot,
      progressRuleHashSnapshot,completedAtUtc,dayKey,createdAtUtc)
      VALUES('ev-goal','u1','g1','2026-W53',5,5,'week',?,?,'Europe/Warsaw','{}',?,?, '2026-12-29',?)""",
      (NOW-1000,NOW+1000,HASH,NOW,NOW))
    assert db.execute("SELECT resolutionStatus FROM CompletionTimeEvidence WHERE id='ev-goal'").fetchone()[0]=='materialized'
    db.commit()
    assert db.execute('PRAGMA foreign_key_check').fetchall()==[]
    return 'PASS: TaskCompletion and GoalCompletion require and consume matching evidence'


def test_reward_decision_dependency_rules():
    db=make_db()
    # An unverified DAY component is permanently marked unverifiable, never pending for later backfill.
    insert_evidence(db,'ev-u',quality='UNVERIFIED_BOOT',status='unverifiable',trust='BOOT_UNVERIFIED',resolved=None,action='act-u')
    db.execute("""INSERT INTO CompletionRewardDecision(
      id,profileId,evidenceId,componentKey,dependencyClass,decisionStatus,reasonCode,componentSnapshotJson,componentHash)
      VALUES('rd-u','u1','ev-u','coins','DAY','unverifiable','time_unverified','{}',?)""",(HASH,))
    try:
        db.execute("""INSERT INTO CompletionRewardDecision(
          id,profileId,evidenceId,componentKey,dependencyClass,decisionStatus,reasonCode,componentSnapshotJson,componentHash)
          VALUES('rd-u-bad','u1','ev-u','coins2','DAY','skipped','time_unverified','{}',?)""",(HASH,))
    except sqlite3.IntegrityError as e:
        assert 'does not match temporal evidence' in str(e), str(e)
    else:
        raise AssertionError('unverified DAY decision accepted as skipped')
    try:
        db.execute("""INSERT INTO CompletionRewardDecision(
          id,profileId,evidenceId,componentKey,dependencyClass,decisionStatus,reasonCode,componentSnapshotJson,componentHash)
          VALUES('rd-u-mismatch','u1','ev-u','xp','DAY','unverifiable','wrong_dependency','{}',?)""",(HASH,))
    except sqlite3.IntegrityError as e:
        assert 'does not match temporal evidence' in str(e), str(e)
    else:
        raise AssertionError('reward decision dependency class was allowed to differ from reward plan')
    # NONE can be granted from an unverified capture only when a matching RewardGrant exists.
    grant_hash=HASH
    db.execute("""INSERT INTO RewardGrant(
      id,profileId,grantBatchId,sourceType,sourceId,componentKey,rewardType,amount,configIntegrityState,
      rewardConfigVersion,rewardConfigHash,idempotencyKey,status,resultType,createdAtUtc)
      VALUES('rg-u','u1','batch-u','habit_completion','ev-u','xp','xp',5,'valid',1,?,'idem-rg-u','granted','xp_aggregate',?)""",(grant_hash,NOW))
    db.execute("""INSERT INTO CompletionRewardDecision(
      id,profileId,evidenceId,componentKey,dependencyClass,decisionStatus,reasonCode,componentSnapshotJson,componentHash,rewardGrantId)
      VALUES('rd-u-xp','u1','ev-u','xp','NONE','granted','non_calendar_reward','{}',?,'rg-u')""",(HASH,))
    db.commit()
    assert db.execute("SELECT experience FROM Pet WHERE profileId='u1'").fetchone()[0]==5
    assert db.execute("SELECT count(*) FROM CurrencyTransaction WHERE profileId='u1'").fetchone()[0]==0
    return 'PASS: unverified DAY is permanently unverifiable; non-calendar XP may grant with exact evidence↔RewardGrant binding'


def test_reward_decision_requires_matching_grant_and_is_immutable():
    db=make_db(); insert_evidence(db,'ev1',action='act1'); insert_habit_completion(db,'ev1')
    db.execute("""INSERT INTO RewardGrant(
      id,profileId,grantBatchId,sourceType,sourceId,componentKey,rewardType,amount,configIntegrityState,
      rewardConfigVersion,rewardConfigHash,idempotencyKey,status,resultType,createdAtUtc)
      VALUES('rg1','u1','batch1','habit_completion','ev1','xp','xp',5,'valid',1,?,'idem1','granted','xp_aggregate',?)""",(HASH,NOW))
    db.execute("""INSERT INTO CompletionRewardDecision(
      id,profileId,evidenceId,componentKey,dependencyClass,decisionStatus,reasonCode,componentSnapshotJson,componentHash,rewardGrantId)
      VALUES('rd1','u1','ev1','xp','NONE','granted','earned','{}',?,'rg1')""",(HASH,))
    try:
        db.execute("UPDATE CompletionRewardDecision SET reasonCode='changed' WHERE id='rd1'")
    except sqlite3.IntegrityError as e:
        assert 'append-only' in str(e), str(e)
    else: raise AssertionError('reward decision update accepted')
    try:
        db.execute("INSERT OR REPLACE INTO CompletionRewardDecision(id,profileId,evidenceId,componentKey,dependencyClass,decisionStatus,reasonCode,componentSnapshotJson,componentHash,rewardGrantId) VALUES('rd2','u1','ev1','xp','NONE','granted','earned','{}',?,'rg1')",(HASH,))
    except sqlite3.IntegrityError:
        pass
    else: raise AssertionError('replace of reward decision accepted')
    db.commit()
    return 'PASS: decision must match exact sourceId/componentKey Grant; append-only and REPLACE guards hold'


def test_evidence_immutability_and_pending_audit():
    db=make_db(); insert_evidence(db,'ev1',action='act1')
    try:
        db.execute("UPDATE CompletionTimeEvidence SET sourcePayloadJson='{}' WHERE id='ev1'")
    except sqlite3.IntegrityError as e:
        assert 'update not allowed' in str(e), str(e)
    else: raise AssertionError('evidence payload mutation accepted')
    # A pending record cannot be manually finalized without its canonical fact.
    try:
        db.execute("UPDATE CompletionTimeEvidence SET resolutionStatus='materialized' WHERE id='ev1'")
    except sqlite3.IntegrityError as e:
        assert 'update not allowed' in str(e), str(e)
    else: raise AssertionError('evidence materialized without canonical fact')
    db.rollback()
    return 'PASS: evidence payload immutable; pending→materialized requires canonical row and is trigger-owned'


def test_profile_and_target_guards():
    db=make_db()
    try:
        insert_evidence(db,'bad','goal_completion','missing',action='bad-action')
    except sqlite3.IntegrityError as e:
        assert 'target does not exist' in str(e), str(e)
    else: raise AssertionError('polymorphic target validation failed')
    insert_evidence(db,'ev1',action='act1')
    try:
        db.execute("UPDATE CompletionTimeEvidence SET profileId='other' WHERE id='ev1'")
    except sqlite3.IntegrityError as e:
        assert 'profileId is immutable' in str(e) or 'update not allowed' in str(e), str(e)
    else: raise AssertionError('profileId reassignment accepted')
    return 'PASS: polymorphic target must exist in the same profile; evidence profile ownership immutable'



def test_integrity_locked_cannot_issue_any_reward():
    db=make_db()
    insert_evidence(db,'ev-lock',quality='UNVERIFIED_INTEGRITY',status='unverifiable',
                    trust='INTEGRITY_LOCKED',resolved=None,action='act-lock')
    try:
        db.execute("""INSERT INTO RewardGrant(
          id,profileId,grantBatchId,sourceType,sourceId,componentKey,rewardType,amount,configIntegrityState,
          rewardConfigVersion,rewardConfigHash,idempotencyKey,status,resultType,createdAtUtc)
          VALUES('rg-lock','u1','batch-lock','habit_completion','ev-lock','xp','xp',5,'valid',1,?,'idem-lock','granted','xp_aggregate',?)""",(HASH,NOW))
    except sqlite3.IntegrityError as e:
        assert 'eligible TIME-001 evidence' in str(e), str(e)
    else:
        raise AssertionError('INTEGRITY_LOCKED completion RewardGrant was accepted')
    try:
        db.execute("""INSERT INTO CompletionRewardDecision(
          id,profileId,evidenceId,componentKey,dependencyClass,decisionStatus,reasonCode,componentSnapshotJson,componentHash)
          VALUES('rd-lock','u1','ev-lock','xp','NONE','granted','integrity_locked','{}',?)""",(HASH,))
    except sqlite3.IntegrityError as e:
        assert 'does not match temporal evidence' in str(e), str(e)
    else:
        raise AssertionError('INTEGRITY_LOCKED reward decision was accepted')
    db.rollback()
    return 'PASS: INTEGRITY_LOCKED blocks all component grants and reward decisions'


def test_pending_evidence_cannot_have_decisions_and_completion_must_match_time():
    db=make_db(); insert_evidence(db,'ev-pending',action='act-pending')
    try:
        db.execute("""INSERT INTO CompletionRewardDecision(
          id,profileId,evidenceId,componentKey,dependencyClass,decisionStatus,reasonCode,componentSnapshotJson,componentHash)
          VALUES('rd-pending','u1','ev-pending','xp','NONE','skipped','not_yet_materialized','{}',?)""",(HASH,))
    except sqlite3.IntegrityError as e:
        assert 'does not match temporal evidence' in str(e), str(e)
    else:
        raise AssertionError('reward decision accepted before canonical materialization')
    try:
        db.execute("""INSERT INTO HabitCompletion(
          id,profileId,habitId,occurrenceKey,localDate,occurredAtUtc,completedAtUtc,timezoneSnapshot,
          dayKey,periodKey,scheduleVersion,scheduleVersionQuality,status,createdAtUtc,updatedAtUtc)
          VALUES('ev-pending','u1','h1','2026-12-29','2026-12-29',?,?, 'Europe/Warsaw','2026-12-29','2026-W53',1,'native','completed',?,?)""",
          (NOW,NOW+1,NOW,NOW))
    except sqlite3.IntegrityError as e:
        assert 'matching verified TIME-001 evidence' in str(e), str(e)
    else:
        raise AssertionError('canonical completion with timestamp mismatch accepted')
    db.rollback()
    return 'PASS: pending evidence cannot receive decisions; canonical timestamp and timezone must match evidence'


tests = [
    test_schema_version_and_fk_integrity,
    test_boot_stability_assumed_quality_is_distinct_and_non_backfilling,
    test_unverified_boot_after_anomaly_retains_anomaly_state,
    test_trusted_habit_evidence_materializes_atomically,
    test_unverified_capture_never_occupies_local_date,
    test_canonical_completion_without_evidence_rejected,
    test_task_and_goal_completion_guards,
    test_reward_decision_dependency_rules,
    test_reward_decision_requires_matching_grant_and_is_immutable,
    test_evidence_immutability_and_pending_audit,
    test_profile_and_target_guards,
    test_integrity_locked_cannot_issue_any_reward,
    test_pending_evidence_cannot_have_decisions_and_completion_must_match_time,
]

if __name__ == '__main__':
    results=[]
    for test in tests:
        results.append(test())
    print('\n'.join(results))
    print(f'ALL {len(results)} TIME-001 TESTS PASSED')
