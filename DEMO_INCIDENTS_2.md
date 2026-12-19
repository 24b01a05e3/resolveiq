# ResolveIQ: 10 more demo incidents (set 2)

New services, titles and log lines, different from set 1. Each was tested on a fresh database: every incident got the right fix, and repeats #19 and #20 recalled #11 and #12.

**Rule:** finish each incident fully (Analyze → Approve #1 → Execute → Verify → Post-mortem) before you create the next one.

In every form: Environment = **production**, Severity = **Let the agent decide**. In the post-mortem, check that *Action taken* is the one listed below and tick **The resolution succeeded**.

For #19 and #20, replace INC-xxxx in the feedback with the number your app gave #11 and #12.


---

## 11. Server / Memory

**Title:** Image resize service crashing - out of memory

**Service:** Image Service

**Description:** Product images are not loading. The image resize service keeps crashing and restarting because it runs out of memory after a few hours.

**Logs:**
```
2026-12-20T08:10:02Z ERROR [image-service] java.lang.OutOfMemoryError: Java heap space
2026-12-20T08:10:05Z WARN [image-service] container killed: OOMKilled (memory limit exceeded)
2026-12-20T08:10:30Z INFO [image-service] pod restarted (restart count 7)
```

**Metrics:**
```json
{"memory_utilization_percent": 98, "error_rate_percent": 30}
```

**Post-mortem:** Root cause = `memory_leak` · Action = `restart_app_service` · Success = Yes · Recovery minutes = **11**

**Engineer feedback:** Heap grew until the pod was OOMKilled. Rolling restart with heap dump fixed it in 11 min. Heap dump shows an image cache that never clears - raise a bug for the dev team.


---

## 12. Security / Auth

**Title:** Mobile app users logged out - JWT signing key expired

**Service:** Mobile API

**Description:** All mobile app users are suddenly logged out and cannot log back in. The API rejects every token as invalid.

**Logs:**
```
2026-12-20T09:00:01Z ERROR [mobile-api] invalid jwt signature: signing key kid=2025-q4 expired
2026-12-20T09:00:03Z WARN [mobile-api] 401 Unauthorized on GET /v2/profile
2026-12-20T09:00:06Z ERROR [mobile-api] authentication failed for 8,450 requests in 1 min
```

**Metrics:**
```json
{"auth_failure_percent": 92, "error_rate_percent": 75}
```

**Post-mortem:** Root cause = `auth_token_expiry` · Action = `rotate_auth_credentials` · Success = Yes · Recovery minutes = **10**

**Engineer feedback:** The JWT signing key expired at the start of the quarter. Rotated to the new key, users could log in again in 10 min. Add key-expiry monitoring.


---

## 13. Network

**Title:** Warehouse cannot reach inventory API - packet loss

**Service:** Inventory API

**Description:** Warehouse scanners cannot update stock. Requests from the warehouse network to the inventory API are dropping or being refused.

**Logs:**
```
2026-12-20T10:15:00Z WARN [inventory-api] packet loss 22% on link warehouse-dc1
2026-12-20T10:15:04Z ERROR [inventory-api] connection refused by 10.40.2.8:8443
2026-12-20T10:15:09Z ERROR [inventory-api] network is unreachable: warehouse-vlan-12
```

**Metrics:**
```json
{"packet_loss_percent": 22, "error_rate_percent": 48}
```

**Post-mortem:** Root cause = `network_connectivity_failure` · Action = `failover_network_route` · Success = Yes · Recovery minutes = **12**

**Engineer feedback:** Primary warehouse link was dropping packets. Failed over to the backup route, scanners worked again in 12 min. Ask the network team to replace the faulty switch.


---

## 14. Integration / Third-party

**Title:** Courier tracking API timing out - orders stuck in 'shipped'

**Service:** Shipping Service

**Description:** Order tracking pages show no updates. Calls to the courier partner's tracking API are timing out, so the shipping service is backed up.

**Logs:**
```
2026-12-20T11:20:00Z ERROR [shipping] upstream request timed out after 20000 ms calling courier-api /track
2026-12-20T11:20:02Z ERROR [shipping] 504 Gateway Timeout from courier-api
2026-12-20T11:20:07Z WARN [shipping] read timed out, 340 requests queued
```

**Metrics:**
```json
{"upstream_latency_ms": 20000, "error_rate_percent": 55}
```

**Post-mortem:** Root cause = `upstream_api_timeout` · Action = `enable_circuit_breaker` · Success = Yes · Recovery minutes = **6**

**Engineer feedback:** Courier API was slow. Circuit breaker stopped the queue from growing and tracking showed the last known status. Fixed in 6 min.


---

## 15. Database / Performance

**Title:** Wallet payments failing - database deadlocks

**Service:** Wallet Service

**Description:** Some wallet top-ups and payments fail randomly. The wallet database shows deadlocks and very slow queries on the transactions table.

**Logs:**
```
2026-12-20T12:05:00Z ERROR [wallet] deadlock detected on table wallet_transactions
2026-12-20T12:05:03Z WARN [wallet] slow query: UPDATE wallet_transactions took 14500 ms
2026-12-20T12:05:09Z ERROR [wallet] lock wait timeout exceeded; try restarting transaction
```

**Metrics:**
```json
{"db_query_time_ms": 14500, "error_rate_percent": 18}
```

**Post-mortem:** Root cause = `slow_database_queries` · Action = `kill_long_running_queries` · Success = Yes · Recovery minutes = **9**

**Engineer feedback:** A stuck batch job held locks on wallet_transactions. Killed the long query, payments worked again in 9 min. Move the batch job to night time.


---

## 16. Deployment / Release

**Title:** Profile page broken after v3.8 release

**Service:** Account Web

**Description:** After this morning's v3.8 release, the 'My profile' page shows an error for every user. Nothing else changed.

**Logs:**
```
2026-12-20T13:00:00Z INFO [account-web] v3.8 deployed to production
2026-12-20T13:01:10Z ERROR [account-web] TypeError: Cannot read properties of undefined (reading 'address') after deployment
2026-12-20T13:01:11Z ERROR [account-web] unhandled exception in ProfilePage, stack trace follows
```

**Metrics:**
```json
{"error_rate_percent": 40}
```

**Post-mortem:** Root cause = `application_bug_deploy` · Action = `rollback_deployment` · Success = Yes · Recovery minutes = **7**

**Engineer feedback:** v3.8 assumed every user has an address. Rolled back to v3.7, profile page worked in 7 min. Add a null check and a test before re-releasing.


---

## 17. Server / Infrastructure

**Title:** Recommendation engine at 100% CPU - homepage slow

**Service:** Recommendation Service

**Description:** The homepage takes 6 seconds to load. The recommendation engine pods are at full CPU after a marketing campaign doubled traffic.

**Logs:**
```
2026-12-20T14:30:00Z WARN [recommendation] high cpu: 99% on 4/4 pods
2026-12-20T14:30:03Z WARN [recommendation] cpu throttling detected
2026-12-20T14:30:06Z WARN [recommendation] load average 24.7
```

**Metrics:**
```json
{"cpu_utilization_percent": 99, "api_latency_ms": 6000}
```

**Post-mortem:** Root cause = `cpu_saturation` · Action = `scale_out_service` · Success = Yes · Recovery minutes = **7**

**Engineer feedback:** Campaign traffic doubled the load. Scaled out from 4 to 8 pods, homepage back to normal in 7 min. Warn the infra team before big campaigns.


---

## 18. Database

**Title:** Loyalty points not updating - too many DB connections

**Service:** Loyalty Service

**Description:** Customers are not getting loyalty points after purchase. The loyalty service cannot open new database connections.

**Logs:**
```
2026-12-20T15:10:00Z ERROR [loyalty] FATAL: too many connections for role loyalty_app
2026-12-20T15:10:02Z ERROR [loyalty] connection pool exhausted: 40/40 in use
2026-12-20T15:10:05Z ERROR [loyalty] unable to acquire connection within 5000 ms
```

**Metrics:**
```json
{"db_connection_utilization_percent": 100, "api_latency_ms": 5000}
```

**Post-mortem:** Root cause = `db_connection_pool_exhaustion` · Action = `increase_db_pool` · Success = Yes · Recovery minutes = **7**

**Engineer feedback:** Same pool exhaustion pattern as the orders database. Agent recommended increasing the pool first, fixed in 7 min. Kill queries was ranked last because it failed before.


---

## 19. Server / Memory (repeat of #11)

**Title:** Notification worker out of memory after 2 days

**Service:** Notification Worker

**Description:** Push notifications stopped. The notification worker slowly uses more memory and crashes after running for about 2 days.

**Logs:**
```
2026-12-20T16:00:00Z WARN [notification-worker] memory usage 95% of limit
2026-12-20T16:02:10Z ERROR [notification-worker] OutOfMemoryError: heap space
2026-12-20T16:02:12Z WARN [notification-worker] OOMKilled, restarting
```

**Metrics:**
```json
{"memory_utilization_percent": 97, "error_rate_percent": 25}
```

**Post-mortem:** Root cause = `memory_leak` · Action = `restart_app_service` · Success = Yes · Recovery minutes = **6**

**Engineer feedback:** Same memory leak pattern as the image service (INC-xxxx). Agent recalled it and the rolling restart fixed it in 6 min, faster than last time.


---

## 20. Security (repeat of #12)

**Title:** Partner API calls rejected - client certificate expired

**Service:** Partner Gateway

**Description:** Our partner integrations stopped working. The partner gateway rejects our calls because the client certificate has expired.

**Logs:**
```
2026-12-20T17:00:00Z ERROR [partner-gateway] certificate has expired: CN=partner-client.shop.example
2026-12-20T17:00:02Z ERROR [partner-gateway] authentication failed: TLS handshake rejected
2026-12-20T17:00:04Z WARN [partner-gateway] 401 Unauthorized from partner-api
```

**Metrics:**
```json
{"auth_failure_percent": 100, "error_rate_percent": 80}
```

**Post-mortem:** Root cause = `auth_token_expiry` · Action = `rotate_auth_credentials` · Success = Yes · Recovery minutes = **6**

**Engineer feedback:** Same expired-credentials pattern as the mobile JWT incident (INC-xxxx). Agent recalled it and rotated the certificate in 6 min. Restart was avoided because it failed before (INC-109).
