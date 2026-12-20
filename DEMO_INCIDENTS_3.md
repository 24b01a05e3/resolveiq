# ResolveIQ: 10 more demo incidents (set 3)

New services, titles and log lines, different from sets 1 and 2. Each was tested after incidents 1-20: every incident gave **2 or 3 recommendations**, the right fix was ranked #1, and repeats #29 and #30 recalled #21 and #25.

**Rule:** finish each incident fully (Analyze → Approve #1 → Execute → Verify → Post-mortem) before you create the next one.

In every form: Environment = **production**, Severity = **Let the agent decide**. In the post-mortem, check that *Action taken* is the one listed below and tick **The resolution succeeded**.

For #29 and #30, replace INC-xxxx in the feedback with the number your app gave #21 and #25.

Note: in #23, *Restart the app* can appear twice, because two approved runbooks both recommend it. Approve either one.


---

## 21. Integration / Third-party

**Title:** Tax calculation API not responding - invoices stuck

**Service:** Billing Service

**Description:** Customers cannot download invoices. The billing service waits for the external tax calculation API, which is not responding.

**Logs:**
```
2026-12-21T09:05:01Z ERROR [billing-service] upstream tax-api request timed out after 30000 ms
2026-12-21T09:05:04Z WARN [billing-service] retrying call to tax-api (attempt 3/3)
2026-12-21T09:05:09Z ERROR [billing-service] 504 Gateway Timeout from tax-api.partner.com
2026-12-21T09:05:12Z WARN [billing-service] connection refused by tax-api.partner.com:443 on retry
```

**Metrics:**
```json
{"upstream_latency_ms": 30000, "api_latency_ms": 31000, "error_rate_percent": 40}
```

**Post-mortem:** Root cause = `upstream_api_timeout` · Action = `enable_circuit_breaker` · Success = Yes · Recovery minutes = **9**

**Engineer feedback:** Tax partner API was down. Turned on the circuit breaker so invoices use the cached tax rate. Fixed in 9 min. Ask the partner for a status page.


---

## 22. Database / Performance

**Title:** Product catalogue page loading in 25 seconds

**Service:** Catalogue Service

**Description:** The product catalogue page is extremely slow. One database query scans the whole products table on every page load.

**Logs:**
```
2026-12-21T10:12:00Z WARN [catalogue-service] slow query 24800 ms: SELECT * FROM products WHERE category_id = ?
2026-12-21T10:12:05Z WARN [catalogue-service] full table scan on products (4.2M rows)
2026-12-21T10:12:09Z ERROR [catalogue-service] request timeout on GET /catalogue
2026-12-21T10:12:12Z WARN [catalogue-service] timeout waiting for idle connection while slow queries hold the pool
```

**Metrics:**
```json
{"db_query_time_ms": 24800, "api_latency_ms": 25000, "db_connection_utilization_percent": 75}
```

**Post-mortem:** Root cause = `slow_database_queries` · Action = `kill_long_running_queries` · Success = Yes · Recovery minutes = **14**

**Engineer feedback:** Missing index on products.category_id. Killed the long-running queries and added the index. Page loads in under 1 s again. Fixed in 14 min.


---

## 23. Server / Memory

**Title:** Chat service memory keeps growing - pods restarting

**Service:** Chat Service

**Description:** Customer support chat disconnects every hour. Chat service memory grows until the pods are killed and restarted.

**Logs:**
```
2026-12-21T11:00:02Z WARN [chat-service] heap usage 96% - GC overhead limit exceeded
2026-12-21T11:00:06Z ERROR [chat-service] java.lang.OutOfMemoryError: GC overhead limit exceeded
2026-12-21T11:00:20Z WARN [chat-service] container OOMKilled, restart count 12
2026-12-21T11:00:25Z WARN [chat-service] high cpu during garbage collection, load average 22
```

**Metrics:**
```json
{"memory_utilization_percent": 97, "cpu_utilization_percent": 88, "error_rate_percent": 25}
```

**Post-mortem:** Root cause = `memory_leak` · Action = `restart_app_service` · Success = Yes · Recovery minutes = **8**

**Engineer feedback:** Websocket sessions were never released. Rolling restart cleared the memory in 8 min. Dev team to fix session cleanup.


---

## 24. Server / Infrastructure

**Title:** Video encoding servers stuck at 100% CPU

**Service:** Video Service

**Description:** Uploaded videos are taking hours to process. All video encoding servers are at full CPU and the queue keeps growing.

**Logs:**
```
2026-12-21T12:30:00Z WARN [video-service] cpu usage 100% on encoder-node-3
2026-12-21T12:30:05Z WARN [video-service] cpu throttling detected, load average 48.2
2026-12-21T12:30:12Z ERROR [video-service] encode queue backlog 3400 jobs
2026-12-21T12:30:15Z WARN [video-service] read timed out fetching source file from storage-api
```

**Metrics:**
```json
{"cpu_utilization_percent": 100, "api_latency_ms": 6000}
```

**Post-mortem:** Root cause = `cpu_saturation` · Action = `scale_out_service` · Success = Yes · Recovery minutes = **12**

**Engineer feedback:** Viral upload spike. Scaled out from 4 to 10 encoder nodes, queue cleared in 12 min. Add a CPU-based autoscaling rule.


---

## 25. Network

**Title:** Store POS terminals offline - VPN tunnel down

**Service:** POS Gateway

**Description:** Card payments in physical stores are failing. Point-of-sale terminals cannot reach the POS gateway because the VPN tunnel is down.

**Logs:**
```
2026-12-21T13:10:00Z ERROR [pos-gateway] connection refused by 172.16.8.4:443
2026-12-21T13:10:03Z WARN [pos-gateway] VPN tunnel store-region-south is down
2026-12-21T13:10:07Z ERROR [pos-gateway] no route to host 172.16.8.4
2026-12-21T13:10:10Z WARN [pos-gateway] read timed out waiting for card-auth response
```

**Metrics:**
```json
{"packet_loss_percent": 60, "error_rate_percent": 70}
```

**Post-mortem:** Root cause = `network_connectivity_failure` · Action = `failover_network_route` · Success = Yes · Recovery minutes = **7**

**Engineer feedback:** Primary VPN tunnel to the south region dropped. Failed over to the backup tunnel, stores took payments again in 7 min. Network team to check the ISP link.


---

## 26. Security / Auth

**Title:** Admin portal login failing - OAuth token expired

**Service:** Admin Portal

**Description:** Staff cannot log in to the admin portal. Every login returns an error saying the OAuth token has expired.

**Logs:**
```
2026-12-21T14:00:01Z ERROR [admin-portal] oauth access token expired for client admin-web
2026-12-21T14:00:03Z WARN [admin-portal] 401 Unauthorized on POST /oauth/token
2026-12-21T14:00:06Z ERROR [admin-portal] token refresh failed: invalid_grant
2026-12-21T14:00:09Z WARN [admin-portal] errors started after deployment of auth-config v12
```

**Metrics:**
```json
{"auth_failure_percent": 95, "error_rate_percent": 80}
```

**Post-mortem:** Root cause = `auth_token_expiry` · Action = `rotate_auth_credentials` · Success = Yes · Recovery minutes = **10**

**Engineer feedback:** OAuth client secret had expired. Rotated the credentials and staff could log in again in 10 min. Add an expiry reminder 30 days ahead.


---

## 27. Deployment / Release

**Title:** Cart totals wrong after v5.2 deploy

**Service:** Cart Service

**Description:** Right after the v5.2 release, cart totals are wrong and many add-to-cart calls fail with errors.

**Logs:**
```
2026-12-21T15:20:00Z INFO [cart-service] release v5.2 deployed to production
2026-12-21T15:21:10Z ERROR [cart-service] NullPointerException in PriceCalculator.applyDiscount after deployment
2026-12-21T15:21:11Z ERROR [cart-service] unhandled exception on POST /cart/items, stack trace follows
2026-12-21T15:21:20Z WARN [cart-service] read timed out calling promotions-api
```

**Metrics:**
```json
{"error_rate_percent": 45, "api_latency_ms": 1500}
```

**Post-mortem:** Root cause = `application_bug_deploy` · Action = `rollback_deployment` · Success = Yes · Recovery minutes = **6**

**Engineer feedback:** v5.2 broke the discount calculation. Rolled back to v5.1, totals correct again in 6 min. Add a cart-total test to the release pipeline.


---

## 28. Database

**Title:** Booking service cannot get a database connection

**Service:** Booking Service

**Description:** Ticket bookings are failing. The booking service cannot get a database connection because all pool connections are in use.

**Logs:**
```
2026-12-21T16:40:00Z ERROR [booking-service] HikariPool-1 - Connection is not available, request timed out after 30000ms
2026-12-21T16:40:03Z ERROR [booking-service] connection pool exhausted: 40/40 active
2026-12-21T16:40:07Z ERROR [booking-service] could not acquire connection from pool
```

**Metrics:**
```json
{"db_connection_utilization_percent": 100, "api_latency_ms": 8000, "error_rate_percent": 30}
```

**Post-mortem:** Root cause = `db_connection_pool_exhaustion` · Action = `increase_db_pool` · Success = Yes · Recovery minutes = **9**

**Engineer feedback:** Pool too small for the concert ticket rush. Increased the pool from 40 to 120, bookings worked again in 9 min.


---

## 29. Integration (repeat of #21)

**Title:** Currency exchange API timing out - checkout prices missing

**Service:** Checkout Service

**Description:** International checkout shows no prices. The checkout service waits for the currency exchange API, which keeps timing out.

**Logs:**
```
2026-12-21T18:00:00Z ERROR [checkout-service] upstream fx-rates-api request timed out after 30000 ms
2026-12-21T18:00:04Z WARN [checkout-service] retrying call to fx-rates-api (attempt 3/3)
2026-12-21T18:00:08Z ERROR [checkout-service] 504 Gateway Timeout from fx-rates-api
2026-12-21T18:00:12Z WARN [checkout-service] connection refused by fx-rates-api:443 on retry
```

**Metrics:**
```json
{"upstream_latency_ms": 30000, "api_latency_ms": 31000, "error_rate_percent": 35}
```

**Post-mortem:** Root cause = `upstream_api_timeout` · Action = `enable_circuit_breaker` · Success = Yes · Recovery minutes = **5**

**Engineer feedback:** Same pattern as INC-xxxx (tax API). Turned on the circuit breaker straight away using memory, cached rates used. Fixed in 5 min.


---

## 30. Network (repeat of #25)

**Title:** Branch office cannot reach HR system - link down

**Service:** HR Portal

**Description:** The Pune branch office cannot open the HR portal. Requests time out because the office network link is down.

**Logs:**
```
2026-12-21T19:15:00Z ERROR [hr-portal] connection refused by 10.60.1.20:443
2026-12-21T19:15:04Z WARN [hr-portal] site link pune-branch is down
2026-12-21T19:15:09Z ERROR [hr-portal] network is unreachable: pune-vlan-4
2026-12-21T19:15:12Z WARN [hr-portal] read timed out loading payroll widget
```

**Metrics:**
```json
{"packet_loss_percent": 55, "error_rate_percent": 60}
```

**Post-mortem:** Root cause = `network_connectivity_failure` · Action = `failover_network_route` · Success = Yes · Recovery minutes = **4**

**Engineer feedback:** Same issue as INC-xxxx (store VPN). Memory pointed to the failover fix, backup link up in 4 min.
