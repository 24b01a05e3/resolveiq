# ResolveIQ: 10 demo incidents that show learning

Tested on a fresh database: all 10 were detected correctly and resolved. Repeats #8, #9 and #10 recalled the earlier incidents #1, #2 and #3, and their scores went up.

**Rule:** finish each incident fully (Analyze → Approve → Execute → Verify → Post-mortem) before you create the next one.

In every form: Environment = **production**, Severity = **Let the agent decide**.


---

## 1. Application

**Title:** Payment API timeout - users cannot pay

**Service:** Payment API

**Description:** Customers see 'Payment failed, try again' at checkout. The payment API is timing out while calling the card processor. Revenue is lost every minute.

**Logs:**
```
2026-12-19T10:02:11Z ERROR [payment-api] upstream request timed out after 30000 ms calling card-processor
2026-12-19T10:02:14Z ERROR [payment-api] 504 Gateway Timeout returned to client
2026-12-19T10:02:20Z WARN [payment-api] read timed out on POST /v1/charges
```

**Metrics:**
```json
{"upstream_latency_ms": 30000, "api_latency_ms": 31000, "error_rate_percent": 42}
```

**Post-mortem:** Root cause = `upstream_api_timeout` · Action = `enable_circuit_breaker` · Success = Yes · Recovery minutes = **8** · Resolution = "Applied enable circuit breaker"

**Engineer feedback:** Card processor was slow; circuit breaker stopped retries piling up and checkout recovered in 8 min. Add an alert on upstream latency > 5s.

---

## 2. Database

**Title:** Orders database connection pool exhausted

**Service:** Order Service

**Description:** Orders are not saving. The order service cannot get a database connection; the pool is full and requests queue up.

**Logs:**
```
2026-12-19T10:20:01Z ERROR [order-service] connection pool exhausted: 50/50 connections in use
2026-12-19T10:20:03Z ERROR [order-service] timeout waiting for idle connection after 10000 ms
2026-12-19T10:20:09Z ERROR [order-service] unable to acquire JDBC connection
```

**Metrics:**
```json
{"db_connection_utilization_percent": 100, "api_latency_ms": 9000, "error_rate_percent": 35}
```

**Post-mortem:** Root cause = `db_connection_pool_exhaustion` · Action = `increase_db_pool` · Success = Yes · Recovery minutes = **10** · Resolution = "Applied increase db pool"

**Engineer feedback:** Pool of 50 was too small for peak traffic. Raised pool size, orders saved again in 10 min. Restart was avoided because it failed before (INC-101).

---

## 3. Server / Infrastructure

**Title:** Search servers at 100% CPU

**Service:** Search Service

**Description:** One search server went down and the load shifted to the others. All search pods now run at 100% CPU and the whole website is slow.

**Logs:**
```
2026-12-19T10:40:00Z WARN [search] cpu throttling detected on 6/6 pods
2026-12-19T10:40:05Z WARN [search] load average 28.4 on search-node-2
2026-12-19T10:40:09Z WARN [search] high cpu: usage above 99%
```

**Metrics:**
```json
{"cpu_utilization_percent": 100, "api_latency_ms": 4800}
```

**Post-mortem:** Root cause = `cpu_saturation` · Action = `scale_out_service` · Success = Yes · Recovery minutes = **9** · Resolution = "Applied scale out service"

**Engineer feedback:** One node failure pushed all load to the rest. Scaling out fixed it in 9 min. Keep a minimum of 2 spare pods.

---

## 4. Network

**Title:** DNS failure - gateway cannot reach payments network

**Service:** API Gateway

**Description:** The API gateway cannot reach the payments network. DNS lookups fail and connections are refused, so every payment call fails.

**Logs:**
```
2026-12-19T11:00:00Z ERROR [api-gateway] dns resolution failed for payments.internal
2026-12-19T11:00:02Z ERROR [api-gateway] connection refused by 10.20.0.15:443
2026-12-19T11:00:05Z ERROR [api-gateway] no route to host payments-vpc
```

**Metrics:**
```json
{"packet_loss_percent": 35, "error_rate_percent": 60}
```

**Post-mortem:** Root cause = `network_connectivity_failure` · Action = `failover_network_route` · Success = Yes · Recovery minutes = **10** · Resolution = "Applied failover network route"

**Engineer feedback:** DNS for payments.internal failed. Failover route restored payments in 10 min. Add a secondary DNS resolver.

---

## 5. Security

**Title:** Login SSL certificate expired at midnight

**Service:** Auth Service

**Description:** At midnight the login service certificate expired. Browsers show 'Not Secure' and logins fail with authentication errors.

**Logs:**
```
2026-12-19T00:00:04Z ERROR [auth-service] certificate has expired: CN=login.shop.example
2026-12-19T00:00:09Z ERROR [auth-service] authentication failed for 1,240 users
2026-12-19T00:00:15Z WARN [auth-service] 401 Unauthorized on POST /login
```

**Metrics:**
```json
{"login_failure_percent": 85, "error_rate_percent": 70}
```

**Post-mortem:** Root cause = `auth_token_expiry` · Action = `rotate_auth_credentials` · Success = Yes · Recovery minutes = **12** · Resolution = "Applied rotate auth credentials"

**Engineer feedback:** Certificate expired at midnight because nobody renewed it. Rotated the certificate, logins worked again in 12 min. Restart was avoided because it failed before (INC-109). Add auto-renewal and a 30-day expiry alert.

---

## 6. Deployment / Release

**Title:** Friday release broke checkout

**Service:** Checkout Web

**Description:** Release 4.2 went out on Friday evening. Right after the deployment, checkout crashes for all users with an unhandled exception.

**Logs:**
```
2026-12-19T18:05:00Z INFO [checkout-web] release 4.2 deployed
2026-12-19T18:06:12Z ERROR [checkout-web] NullPointerException in CartService.applyCoupon after deployment
2026-12-19T18:06:13Z ERROR [checkout-web] unhandled exception, stack trace follows
```

**Metrics:**
```json
{"error_rate_percent": 55, "api_latency_ms": 1200}
```

**Post-mortem:** Root cause = `application_bug_deploy` · Action = `rollback_deployment` · Success = Yes · Recovery minutes = **9** · Resolution = "Applied rollback deployment"

**Engineer feedback:** Release 4.2 had a null coupon bug. Rollback fixed checkout in 9 min. Add a coupon test and avoid Friday-evening releases.

---

## 7. Performance / Data

**Title:** Finance report takes 30 seconds and times out

**Service:** Reporting Service

**Description:** The daily finance report loads for 30 seconds and then times out. The database shows slow queries and lock waits.

**Logs:**
```
2026-12-19T09:00:00Z WARN [reporting] slow query: SELECT ... FROM ledger took 28000 ms
2026-12-19T09:00:30Z ERROR [reporting] lock wait timeout exceeded on table ledger
2026-12-19T09:00:31Z ERROR [reporting] statement timeout
```

**Metrics:**
```json
{"db_query_time_ms": 28000, "api_latency_ms": 30000}
```

**Post-mortem:** Root cause = `slow_database_queries` · Action = `kill_long_running_queries` · Success = Yes · Recovery minutes = **11** · Resolution = "Applied kill long running queries"

**Engineer feedback:** Report query locked the ledger table. Killed the long query, report loaded in 11 min. Add an index and move the report to a read replica.

---

## 8. Integration / Third-party (repeat of #1)

**Title:** OTP SMS vendor timing out - users cannot log in

**Service:** Notification Service

**Description:** Our app is fine, but the SMS/OTP vendor is not responding. OTP requests time out, so no user can log in.

**Logs:**
```
2026-12-19T12:00:00Z ERROR [notification] upstream request timed out calling sms-vendor /send-otp
2026-12-19T12:00:02Z ERROR [notification] 504 Gateway Timeout from sms-vendor
2026-12-19T12:00:05Z ERROR [notification] deadline exceeded after 15000 ms
```

**Metrics:**
```json
{"upstream_latency_ms": 15000, "error_rate_percent": 90}
```

**Post-mortem:** Root cause = `upstream_api_timeout` · Action = `enable_circuit_breaker` · Success = Yes · Recovery minutes = **5** · Resolution = "Applied enable circuit breaker"

**Engineer feedback:** Same pattern as the payment timeout (INC-1001), only a different vendor. Agent recalled it and the circuit breaker fixed it in 5 min, faster than last time.

---

## 9. Database (repeat of #2)

**Title:** Orders database pool exhausted again during sale

**Service:** Order Service

**Description:** During the evening sale the orders database pool is full again. Same symptoms as last time: orders not saving.

**Logs:**
```
2026-12-19T19:00:00Z ERROR [order-service] connection pool exhausted: 100/100 connections in use
2026-12-19T19:00:02Z ERROR [order-service] too many connections
2026-12-19T19:00:04Z ERROR [order-service] timeout waiting for idle connection
```

**Metrics:**
```json
{"db_connection_utilization_percent": 99, "api_latency_ms": 7000}
```

**Post-mortem:** Root cause = `db_connection_pool_exhaustion` · Action = `increase_db_pool` · Success = Yes · Recovery minutes = **6** · Resolution = "Applied increase db pool"

**Engineer feedback:** Pool exhausted again during the sale. Agent recalled the earlier fix (INC-1002), so we resolved it in 6 min instead of 10. Plan pool size before sales.

---

## 10. Cloud (repeat of #3)

**Title:** Auto-scaling did not start during sale - search CPU 100%

**Service:** Search Service

**Description:** Traffic jumped during the sale and cloud auto-scaling did not add servers. Search CPU is at 100% and pages hang.

**Logs:**
```
2026-12-19T19:30:00Z WARN [search] autoscaler: scale-up event not triggered
2026-12-19T19:30:04Z WARN [search] cpu throttling detected on 6/6 pods
2026-12-19T19:30:08Z WARN [search] load average 33.1
```

**Metrics:**
```json
{"cpu_utilization_percent": 99, "api_latency_ms": 5200}
```

**Post-mortem:** Root cause = `cpu_saturation` · Action = `scale_out_service` · Success = Yes · Recovery minutes = **5** · Resolution = "Applied scale out service"

**Engineer feedback:** Same CPU saturation as INC-1003; autoscaler did not trigger. Agent recalled scale-out and fixed it in 5 min. Fix the autoscaler threshold.

---
