# LogiX-VN — Scalable AI Parcel Image Classification

## 1. Application and Load Assumptions

### 1.1. Application Overview

LogiX-VN là hệ thống AI phân loại ảnh kiện hàng, hỗ trợ nhân viên kho logistics tự động nhận diện nhóm kiện hàng nhằm phục vụ quá trình phân loại và điều phối vận chuyển.

Hệ thống sử dụng model ResNet18 và kế thừa pipeline đã được benchmark trong S1.

Mục tiêu là mở rộng từ ứng dụng phục vụ một người dùng lên 100 người dùng hoặc camera stations, đồng thời kiểm soát latency, resource consumption và khả năng phục hồi khi xảy ra lỗi.

### 1.2. Request Lifecycle

1. Camera hoặc nhân viên kho gửi ảnh kiện hàng.
2. API Gateway xác thực, kiểm tra và điều phối request.
3. CPU Preprocessing thực hiện decode, resize và normalize ảnh.
4. Inference Queue tiếp nhận ảnh đã xử lý và điều phối batch.
5. GPU Inference thực hiện dự đoán bằng ResNet18.
6. Result Service lưu kết quả và trả response.

### 1.3. Load Assumptions

| Parameter                      |  Value |
| ------------------------------ | -----: |
| Current users                  |      1 |
| Target users / camera stations |    100 |
| Scaling factor                 |   100x |
| Peak requests/user/second      |     10 |
| Peak RPS                       |   1000 |
| Peak-to-average ratio          |      4 |
| Average RPS                    |    250 |
| End-to-end P95 SLO             | 200 ms |
| Images per request             |      1 |

Giả định mỗi camera station có thể gửi tối đa 10 ảnh mỗi giây trong thời gian cao điểm. Tải trung bình được giả định bằng 25% tải cao điểm vì hoạt động xử lý kiện hàng không đồng đều trong ngày.

SLO 200 ms được lựa chọn nhằm hỗ trợ phân loại kiện hàng gần thời gian thực.

Đây là giả định thiết kế, không phải production traffic đã được đo.

Nếu peak traffic tăng lên 3000 RPS, hệ thống phải tính toán lại replica sizing, GPU quota và giới hạn hàng đợi thay vì giả định cấu hình hiện tại vẫn đáp ứng được.

## 2. Workload and Bottleneck Analysis

### 2.1. Workload Classification

| Component           | Bottleneck | Execution model     |
| ------------------- | ---------- | ------------------- |
| API Gateway         | I/O-bound  | Async               |
| Image Preprocessing | CPU-bound  | Threads / Processes |
| Inference Queue     | I/O-bound  | Async               |
| GPU Inference       | GPU-bound  | Batched inference   |
| Result Service      | I/O-bound  | Async               |

### 2.2. Evidence from S1

| Metric                 | Measured value |
| ---------------------- | -------------: |
| GPU                    |       Tesla T4 |
| Selected configuration |      loss-sync |
| Training throughput    |   977.49 img/s |
| Inference throughput   |  1793.80 img/s |
| Inference batch size   |             16 |
| P95 inference latency  |       3.891 ms |
| Cold start             |     0.283523 s |
| Prediction agreement   |           100% |

Evidence: `results/s1.json` và `results/s1/bench_loss-sync.json`.

GPU inference capacity trong thiết kế được giả định là 1200 requests/s/replica, thấp hơn khoảng 33% so với benchmark throughput.

Mức giảm này tạo khoảng dự phòng cho production serving overhead, truyền dữ liệu và batching. Giá trị 1200 RPS cần được xác nhận bằng load testing thực tế.

### 2.3. Evidence from S2

| Experiment                 | Measured result | Design decision                                              |
| -------------------------- | --------------: | ------------------------------------------------------------ |
| W1 Processes               |           2.83x | Processes cho Python thuần CPU-bound                         |
| W2 Threads                 |           7.73x | Threads cho native operations có thể giải phóng GIL          |
| W3 Async                   |           8.20x | Async cho network I/O                                        |
| Sharding imbalance         |           1.03x | Stable hash trên parcel ID                                   |
| CPU policy P95 wait        |           114 s | Không dùng CPU làm tín hiệu duy nhất cho I/O-bound workloads |
| Queue policy P95 wait      |             3 s | Ưu tiên queue depth cho inference autoscaling                |
| Autoscaling cost reduction |          97.74% | Cân bằng resource cost và waiting penalty                    |

Evidence: `results/s2.json` và các benchmark artifacts trong `results/s2/`.

Các kết quả S2 hỗ trợ lựa chọn execution model nhưng không được xem là throughput thực tế của image preprocessing hoặc API Gateway.

## 3. Capacity Planning

### 3.1. Replica Sizing

Công thức:

`replicas = ceil(peak_rps * load_share / (per_replica_rps * target_util))`

Với peak traffic 1000 RPS, load share 1.0 và target utilization 0.7:

| Tier              | Capacity/replica | Target utilization | Peak replicas | Min replicas |
| ----------------- | ---------------: | -----------------: | ------------: | -----------: |
| API Gateway       |          500 RPS |                70% |             3 |            2 |
| CPU Preprocessing |          400 RPS |                70% |             4 |            2 |
| GPU Inference     |         1200 RPS |                70% |             2 |            1 |
| Result Service    |          600 RPS |                70% |             3 |            2 |
| Total             |                  |                    |            12 |            7 |

Ví dụ GPU sizing:

`ceil(1000 / (1200 * 0.7)) = 2 GPUs`

Capacity của các tầng CPU và I/O là giả định cần được benchmark trước khi triển khai production.

### 3.2. Little's Law

`L = lambda * W`

Trong đó L là số request trung bình đang tồn tại trong một tầng và W là thời gian lưu trú trung bình của request tại tầng đó.

| Tier                  | Assumed mean residence time | In-flight requests at peak |
| --------------------- | --------------------------: | -------------------------: |
| API Gateway           |                       20 ms |                         20 |
| CPU Preprocessing     |                       30 ms |                         30 |
| GPU Queue + Inference |                      100 ms |                        100 |
| Result Service        |                       30 ms |                         30 |
| Total                 |                      180 ms |                        180 |

Các giá trị W là giả định dùng cho sizing, không phải kết quả đo latency trung bình trong production.

### 3.3. Latency Budget

| Component             | Budget |
| --------------------- | -----: |
| API Gateway           |  20 ms |
| CPU Preprocessing     |  30 ms |
| GPU Queue + Inference | 100 ms |
| Result Service        |  30 ms |
| Additional headroom   |  20 ms |
| Total                 | 200 ms |

Latency budget là mục tiêu thiết kế. Việc cộng các budget không chứng minh hệ thống đạt P95 SLO; cần đo end-to-end latency distribution bằng load testing.

### 3.4. Cold Start Headroom

`Arrivals during cold start = peak_rps * cold_start_s`

| Tier              | Cold start | Incoming requests |
| ----------------- | ---------: | ----------------: |
| API Gateway       |        2 s |              2000 |
| CPU Preprocessing |        3 s |              3000 |
| GPU Inference     | 0.283523 s | Approximately 284 |
| Result Service    |        2 s |              2000 |

Đây là số request đến trong quá trình khởi động replica mới, không nhất thiết là số request tích lũy trong queue.

GPU cold start từ S1 không bao gồm đầy đủ Kubernetes scheduling, image pulling và container initialization.

Nếu cold start production là 30 giây, tại peak traffic sẽ có 30000 request đến trong khoảng thời gian đó. Vì vậy, hệ thống cần warm capacity, bounded queues, admission control và predictive scaling cho giờ cao điểm.

## 4. System Architecture

### 4.1. Architecture Diagram

```mermaid
flowchart TD
    U["Warehouse Users / Cameras"] --> LB["Load Balancer"]
    LB --> API["API Gateway - Deployment"]
    API --> CPU["CPU Preprocessing - Deployment"]
    CPU --> Q["Inference Queue"]
    Q --> GPU1["GPU Inference Replica 1 - Tesla T4"]
    Q --> GPU2["GPU Inference Replica 2 - Tesla T4"]
    GPU1 --> R["Result Service - Deployment"]
    GPU2 --> R
    R --> DB["Managed Database"]
    R --> OS["Object Storage"]
    R -. "Response via Gateway" .-> API

    API -. "Concurrency" .-> M["Monitoring / Prometheus"]
    CPU -. "CPU utilization" .-> M
    Q -. "Queue depth" .-> M
    GPU1 -. "Latency / Readiness" .-> M
    GPU2 -. "Latency / Readiness" .-> M
    R -. "Concurrency" .-> M

    M --> A["HPA / KEDA"]
    A -. "Scale" .-> API
    A -. "Scale" .-> CPU
    A -. "Scale" .-> GPU1
    A -. "Scale" .-> GPU2
    A -. "Scale" .-> R
```

### 4.2. Component Responsibilities

| Component         | Responsibility                              | Deployment type         |
| ----------------- | ------------------------------------------- | ----------------------- |
| Load Balancer     | Request routing                             | Managed                 |
| API Gateway       | Authentication, validation, rate limiting   | Deployment              |
| CPU Preprocessing | Decode, resize, normalize images            | Deployment              |
| Inference Queue   | Buffering, backpressure, batch coordination | Managed queue or broker |
| GPU Inference     | ResNet18 inference                          | Deployment              |
| Result Service    | Persist results and return responses        | Deployment              |
| Database          | Store classification results                | Managed                 |
| Object Storage    | Store parcel images                         | Managed                 |
| Monitoring        | Collect metrics and alerts                  | Infrastructure service  |

Các dịch vụ hạ tầng hỗ trợ cần được sizing riêng khi triển khai production.

### 4.3. Autoscaling Strategy

| Tier              | Scaling signal  | Reason                                    |
| ----------------- | --------------- | ----------------------------------------- |
| API Gateway       | Concurrency     | Chủ yếu thực hiện network I/O             |
| CPU Preprocessing | CPU utilization | Chủ yếu thực hiện tính toán và xử lý ảnh  |
| GPU Inference     | Queue depth     | Phản ánh backlog cần GPU xử lý            |
| Result Service    | Concurrency     | Chủ yếu thực hiện database và storage I/O |

GPU inference autoscaler sử dụng queue depth làm tín hiệu chính, kết hợp readiness và latency để giám sát.

Worker đang cold start chưa được tính là available serving capacity.

Các worker đã Ready mới được nhận inference tasks.

Queue phải có giới hạn và request deadline. Khi hệ thống không thể xử lý request trong latency budget, admission control từ chối hoặc yêu cầu client retry thay vì để hàng đợi tăng vô hạn.

Dynamic batching sử dụng batch size tối đa 16 và giới hạn thời gian chờ gom batch, dự kiến 5 ms.

### 4.4. Data Distribution

Sử dụng parcel ID và stable hash để phân vùng dữ liệu khi cần.

Kết quả S2 cho thấy stable SHA256 hashing kết hợp parcel-level key đạt 100% processing correctness và load imbalance 1.03x trong bài thực nghiệm.

Trong production, queue acknowledgement và idempotency key cũng cần được sử dụng để kiểm soát duplicate processing khi worker gặp lỗi hoặc request được retry.

Sharding một mình không đảm bảo exactly-once delivery trong hệ thống phân tán.

## 5. GPU Resource Allocation

### 5.1. GPU Selection

| Parameter               | Value           |
| ----------------------- | --------------- |
| GPU type                | NVIDIA Tesla T4 |
| GPUs per replica        | 1               |
| Minimum GPUs            | 1               |
| Peak GPUs               | 2               |
| Sharing strategy        | Dedicated       |
| Model                   | ResNet18        |
| Maximum inference batch | 16              |

Tesla T4 được lựa chọn vì đây là GPU đã sử dụng để thu thập benchmark S1.

### 5.2. GPU Sharing Alternatives

| Strategy     | Evaluation                                                        |
| ------------ | ----------------------------------------------------------------- |
| Dedicated    | Hiệu năng dễ dự đoán, hạn chế contention                          |
| Time-slicing | Có thể tăng utilization nhưng không đảm bảo performance isolation |
| MPS          | Hỗ trợ chia sẻ GPU giữa CUDA processes nhưng tăng độ phức tạp     |
| MIG          | Không được hỗ trợ trên Tesla T4                                   |

Dedicated GPU là phương án được lựa chọn cho inference service nhằm ưu tiên latency predictability.

### 5.3. Multi-team Resource Quota

Giả định hệ thống có hai nhóm workload:

- Online inference: ưu tiên cao, phục vụ người dùng.
- Model training và offline evaluation: ưu tiên thấp hơn, có thể chờ tài nguyên.

Đề xuất sử dụng GPU resource requests và limits cho inference pods.

Kueue có thể được sử dụng để quản lý admission và quota của batch training Jobs:

- Bảo vệ GPU capacity dành cho online inference.
- Chỉ admit training Jobs khi có GPU capacity phù hợp.
- Cho phép training workload mượn tài nguyên chưa sử dụng theo chính sách quản trị.

Kueue không thay thế HPA hoặc KEDA trong việc scale online inference Deployments.

### 5.4. Availability Trade-off

Một GPU ở minimum load giúp giảm chi phí nhưng tạo single point of failure cho inference.

Hai GPU ở peak load giúp hệ thống tiếp tục phục vụ khi một GPU gặp lỗi, nhưng GPU còn lại có thể phải hoạt động vượt target utilization 70%.

Để tăng availability, có thể duy trì hai GPU Ready ngay cả ở tải thấp và bổ sung GPU dự phòng khi peak traffic. Phương án này cần nhiều GPU-hours hơn và sẽ được phân tích trong phần chi phí.

## 6. Kubernetes Manifests

### 6.1. Manifest Overview

| Manifest                       | Kubernetes Resource                 | Responsibility                                                            |
| ------------------------------ | ----------------------------------- | ------------------------------------------------------------------------- |
| `manifests/deployment.yaml`    | Deployment                          | GPU allocation, model configuration, container lifecycle và health probes |
| `manifests/service.yaml`       | Service                             | Stable internal endpoint và traffic routing                               |
| `manifests/scaledobject.yaml`  | ScaledObject, TriggerAuthentication | Queue-based autoscaling và Redis authentication                           |
| `manifests/resourcequota.yaml` | Namespace, ResourceQuota            | Namespace isolation và giới hạn GPU allocation                            |

### 6.2. GPU Deployment Configuration

- Model: ResNet18.
- GPU: NVIDIA Tesla T4.
- GPU allocation: 1 dedicated GPU per replica.
- Minimum replicas: 1.
- Peak replicas: 2.
- Maximum batch size: 16.
- Maximum batch waiting time: 5 ms.

Startup probe cho phép container có thời gian khởi tạo CUDA, load model và warm-up.

Readiness probe chỉ được trả HTTP 200 khi model đã load thành công và có khả năng thực hiện inference.

Liveness probe phát hiện container không còn hoạt động bình thường để Kubernetes thực hiện restart khi cần.

Queue consumers cũng phải kiểm tra trạng thái model readiness trước khi nhận inference tasks.

### 6.3. Service Discovery

ClusterIP Service cung cấp endpoint nội bộ ổn định:

`http://gpu-inference.logix-inference.svc.cluster.local:8000`

Các thành phần khác không cần biết Pod IP cụ thể.

Service chỉ định tuyến traffic đến các Pods đủ điều kiện nhận traffic. Queue consumption, acknowledgement và dynamic batching phải được thực hiện bởi application logic.

### 6.4. Queue-based Autoscaling

KEDA theo dõi số lượng inference tasks đang chờ trong Redis List.

| Parameter                      |       Value |
| ------------------------------ | ----------: |
| Minimum replicas               |           1 |
| Maximum replicas               |           2 |
| Target queue depth per replica |          40 |
| Polling interval               |   5 seconds |
| Scale-up stabilization         |   0 seconds |
| Scale-down stabilization       | 120 seconds |

Ước lượng số replicas mong muốn:

`desired_replicas = max(1, min(2, ceil(queue_depth / 40)))`

Với effective capacity 840 requests/s/GPU, thời gian xử lý 40 request đang chờ nếu không có request mới đến là:

`40 / 840 = 0.0476 seconds`

Threshold 40 là giả định ban đầu dựa trên latency budget, cần được điều chỉnh bằng load testing.

KEDA không tái hiện chính xác queue policy đã thực nghiệm trong S2. Kết quả S2 chỉ cung cấp bằng chứng hỗ trợ việc lựa chọn queue depth thay cho CPU utilization làm scaling signal chính.

Do autoscaling và GPU startup có thể mất nhiều thời gian hơn SLO 200 ms, hệ thống cần kết hợp pre-scaling, bounded queues, request deadlines và admission control.

### 6.5. GPU Resource Quota

Namespace `logix-inference` được giới hạn tối đa hai GPU thông qua ResourceQuota.

ResourceQuota giúp kiểm soát tổng GPU allocation nhưng không đảm bảo GPU vật lý luôn sẵn sàng và không tự động dành riêng GPU cho inference workload.

Kueue được đề xuất cho các batch training Jobs khi triển khai môi trường multi-team. Online inference Deployments được quản lý bằng KEDA và Kubernetes resource policies.

Quota hai GPU có thể cản trở rolling update khi Deployment cần tạo thêm Pod. Production cần cấu hình rollout strategy phù hợp hoặc cấp thêm GPU quota dự phòng.

### 6.6. Deployment Prerequisites and Limitations

Các manifests là architecture design artifacts, chưa phải production-ready deployment.

Các điều kiện cần hoàn thiện trước khi triển khai:

- Kubernetes cluster có GPU nodes tương thích.
- NVIDIA drivers, container runtime và NVIDIA Device Plugin.
- Dedicated GPU configuration.
- Container image chứa model ResNet18 và inference API.
- Model loading, warm-up và health endpoints.
- Redis queue backend, TLS và authentication secret.
- KEDA operator và CRDs.
- Task acknowledgement, retry, idempotency và recovery mechanisms.
- Prometheus metrics, dashboards và alerting.
- Production load testing và failure testing.

Manifest validation chỉ xác nhận cấu trúc YAML và các điều kiện mà lab checker hỗ trợ; không chứng minh hệ thống đã hoạt động trên Kubernetes hoặc đạt production SLO.

## 7. Failure Scenarios and Fault Tolerance

### 7.1. GPU Out-of-Memory or CUDA Execution Failure

**Scenario:** GPU worker gặp CUDA Out-of-Memory hoặc CUDA execution error khi thực hiện inference cho một batch ảnh kiện hàng.

**Detection:**

- GPU memory utilization.
- CUDA error count.
- Container restart count.
- Readiness probe failures.

**Response:**

- Ngừng nhận inference tasks mới.
- Thu hồi các task chưa được acknowledge.
- Giảm batch size nếu nguyên nhân là thiếu GPU memory.
- Restart hoặc thay thế GPU worker nếu CUDA context không thể phục hồi.
- Chỉ tiếp tục nhận task sau khi model load và warm-up thành công.

**Trade-off:** Giảm batch size có thể giảm throughput nhưng giúp hệ thống tiếp tục hoạt động trong điều kiện tài nguyên hạn chế.

### 7.2. Inference Queue Overload

**Scenario:** Nhiều camera đồng thời gửi ảnh kiện hàng khiến tốc độ request đến vượt quá GPU serving capacity.

**Detection:**

- Inference queue depth.
- Oldest task age.
- Request arrival rate.
- End-to-end P95 latency.
- Number of Ready GPU replicas.

**Response:**

- Yêu cầu KEDA tăng số GPU replicas trong giới hạn từ 1 đến 2.
- Giới hạn kích thước hàng đợi.
- Thực hiện admission control dựa trên capacity và request deadline.
- Trả HTTP 429 hoặc HTTP 503 khi không thể tiếp nhận thêm request.
- Yêu cầu client retry với exponential backoff và jitter trong giới hạn phù hợp.

**Early detection:** Sử dụng queue depth và oldest task age để phát hiện quá tải trước khi end-to-end latency vượt SLO.

Kết quả S2 cho thấy queue-based scaling giảm P95 waiting time từ 114 giây xuống 3 giây so với CPU-based scaling trong cùng simulation.

Tuy nhiên, kết quả này không chứng minh production inference đạt SLO 200 ms. Vì vậy, cần kết hợp autoscaling với pre-scaling và warm capacity.

### 7.3. Worker Failure During Parcel Classification

**Scenario:** GPU worker nhận task nhưng bị crash trước khi lưu kết quả hoặc acknowledge task.

**Detection:**

- Unacknowledged task count.
- Processing timeout.
- Worker health metrics.
- Duplicate request count.

**Response:**

- Atomically move task từ pending queue sang processing queue khi worker nhận task.
- Theo dõi processing lease hoặc timeout.
- Recover và requeue các task chưa hoàn thành khi worker gặp lỗi.
- Chỉ acknowledge sau khi kết quả đã được lưu thành công.
- Sử dụng idempotency key để tránh lưu trùng kết quả.
- Giới hạn retry và chuyển task không thể phục hồi vào dead-letter queue.

**Delivery semantics:** At-least-once processing kết hợp idempotent persistence.

Stable hashing từ S2 hỗ trợ phân phối task đồng đều, nhưng không tự đảm bảo exactly-once delivery. Redis List cần được bổ sung application-level recovery logic.

### 7.4. Model Loading or Warm-up Failure

**Scenario:** ResNet18 không thể load do model artifact bị lỗi, CUDA initialization failure hoặc runtime không tương thích.

**Detection:**

- Startup probe failures.
- Readiness probe failures.
- Model initialization error count.
- Model loading duration.

**Response:**

- Giữ worker ở trạng thái Not Ready.
- Không cho worker nhận inference traffic hoặc queue tasks.
- Restart container theo Kubernetes lifecycle.
- Alert khi model initialization thất bại liên tục.
- Roll back về model version đã được xác nhận hoạt động.

**Early detection:** Kiểm tra model artifact và thực hiện smoke inference trước khi đánh dấu worker Ready.

### 7.5. Corrupted or Unsupported Parcel Images

**Scenario:** Camera gửi ảnh bị hỏng, sai định dạng hoặc vượt giới hạn kích thước cho phép.

**Detection:**

- Image decoding error count.
- Invalid image request rate.
- Rejected request count.

**Response:**

- Kiểm tra kích thước và định dạng ảnh tại API hoặc preprocessing layer.
- Trả client error phù hợp.
- Không retry các lỗi dữ liệu đầu vào không thể phục hồi.
- Không đưa ảnh không hợp lệ vào GPU inference queue.
- Theo dõi tỷ lệ lỗi theo camera station để phát hiện thiết bị gặp sự cố.

**Benefit:** Bảo vệ GPU capacity và ngăn một camera lỗi ảnh hưởng đến toàn bộ hệ thống.

### 7.6. Availability and Redundancy

| Scenario                             | Expected behavior                                                    |
| ------------------------------------ | -------------------------------------------------------------------- |
| One GPU fails at minimum capacity    | Temporary inference interruption until recovery                      |
| One GPU fails at peak capacity       | Remaining GPU continues serving with reduced capacity                |
| All GPUs become unavailable          | Reject new inference requests and recover workers                    |
| GPU worker startup is delayed        | Existing Ready workers continue processing within available capacity |
| Sudden traffic exceeds peak capacity | Admission control and bounded queues prevent unbounded backlog       |

At peak load, two GPU replicas provide:

`2 × 1200 × 0.7 = 1680 RPS`

After losing one GPU:

`1 × 1200 × 0.7 = 840 RPS`

Remaining effective capacity is below the assumed peak demand of 1000 RPS. Therefore, the system cannot guarantee the target utilization and SLO during a GPU failure.

To tolerate one GPU failure at peak load while maintaining the target utilization, the system would require:

`ceil(1000 / (1200 × 0.7)) + 1 = 3 GPUs`

A higher-availability alternative would maintain two GPUs at minimum load and three GPUs at peak load, distributed across separate GPU nodes to reduce correlated failures. This alternative requires changes to the autoscaling limits, GPU quota and deployment configuration.

The baseline design prioritizes cost efficiency and recoverability rather than uninterrupted high availability.

### 7.7. Monitoring and Alerting

| Metric                    | Proposed alert condition                      |
| ------------------------- | --------------------------------------------- |
| End-to-end P95 latency    | Above 200 ms                                  |
| Oldest inference task age | Above 50 ms                                   |
| Queue depth               | Above 40 tasks per Ready GPU                  |
| Ready GPU replicas        | Below the desired number                      |
| CUDA execution errors     | Any CUDA execution failure requiring recovery |
| GPU memory utilization    | Above 90% for a sustained period              |
| Invalid image rate        | Above 5% for a sustained period               |

Alert thresholds are initial design assumptions and must be calibrated using production load tests and observed workload behavior.

All failure recovery mechanisms described above are proposed architecture behaviors, not verified production implementations.

## 8. Cost Analysis and Trade-offs

### 8.1. Cost Assumptions

| Parameter                   |           Value |
| --------------------------- | --------------: |
| GPU type                    | NVIDIA Tesla T4 |
| Estimated GPU hourly price  |           $0.50 |
| Minimum GPU replicas        |               1 |
| Peak GPU replicas           |               2 |
| Average traffic             |         250 RPS |
| Peak traffic                |        1000 RPS |
| Operating time              |    24 hours/day |
| Peak capacity allocation    |     6 hours/day |
| Minimum capacity allocation |    18 hours/day |

GPU hourly price là giả định phục vụ capacity planning, không phải báo giá chính thức của cloud provider.

### 8.2. GPU-hours per Day

Minimum capacity:

`1 × 24 = 24 GPU-hours/day`

Peak capacity:

`2 × 24 = 48 GPU-hours/day`

Estimated daily GPU consumption:

`(1 × 18) + (2 × 6) = 30 GPU-hours/day`

Estimated daily GPU cost:

`30 × $0.50 = $15/day`

Estimated monthly GPU cost:

`$15 × 30 = $450/month`

### 8.3. Cost per 1,000 Requests

Estimated daily request volume:

`250 × 86400 = 21,600,000 requests/day`

Estimated GPU cost per 1,000 requests:

`($15 / 21,600,000) × 1000 = $0.00069444`

Thời gian cấp phát peak capacity không đồng nghĩa với việc traffic duy trì liên tục ở mức 1000 RPS trong sáu giờ.

Chi phí trên chỉ tính GPU allocation, chưa bao gồm CPU instances, database, Redis, object storage, network, monitoring và Kubernetes infrastructure.

### 8.4. Deployment Alternatives

| Metric         | Cost Optimization | Baseline | High Availability |
| -------------- | ----------------: | -------: | ----------------: |
| Minimum GPUs   |                 0 |        1 |                 2 |
| Peak GPUs      |                 2 |        2 |                 3 |
| GPU-hours/day  |                12 |       30 |                54 |
| GPU cost/day   |                $6 |      $15 |               $27 |
| GPU cost/month |              $180 |     $450 |              $810 |

#### Option A — Cost Optimization

Scale GPU workers to zero outside scheduled operating hours.

Benefits:

- Reduce idle GPU consumption.
- Reduce estimated GPU cost by 60% compared with the baseline.

Trade-offs:

- Không duy trì khả năng phục vụ inference 24/7.
- Cold start có thể làm vi phạm latency SLO nếu không pre-warm trước giờ hoạt động.
- Không phù hợp với request phát sinh ngoài lịch vận hành.

Phương án này chỉ phù hợp nếu workload có thể giới hạn trong sáu giờ hoạt động mỗi ngày. Không giả định rằng phương án này phục vụ cùng lượng request và cung cấp cùng availability với baseline.

#### Option B — Baseline

Maintain one GPU during normal traffic and scale to two GPUs during peak demand.

Benefits:

- Maintain warm inference capacity.
- Support the assumed peak traffic of 1000 RPS under normal operating conditions.
- Balance GPU allocation cost and serving capacity.
- Avoid scale-to-zero cold starts.

Trade-offs:

- Một GPU bị lỗi ở minimum capacity có thể khiến inference tạm thời gián đoạn.
- Autoscaling có thể không phản ứng đủ nhanh trước sudden traffic spikes.
- Không đảm bảo N+1 redundancy tại peak load.

#### Option C — High Availability

Maintain two GPUs during normal traffic and provision three GPUs during peak demand.

Benefits:

- Maintain serving capacity after losing one GPU, provided replicas are distributed across independent GPU nodes.
- Improve resilience against GPU worker failures.
- Reduce dependence on reactive autoscaling.

Trade-offs:

- Increase estimated GPU cost by 80% compared with the baseline.
- Require additional GPU nodes, quota and scheduling policies.
- Increase idle resource consumption.

### 8.5. Cost and Availability Break-even

Additional cost of High Availability:

`$27 - $15 = $12/day`

`$12 × 30 = $360/month`

High Availability trở nên hợp lý về mặt kinh tế nếu giá trị tổn thất kỳ vọng mà phương án này giúp tránh được vượt quá $360 mỗi tháng, trong phạm vi so sánh GPU-only cost.

Ví dụ, giả định mỗi phút inference downtime gây thiệt hại $10:

`$360 / $10 = 36 minutes/month`

Nếu phương án High Availability giúp tránh được hơn 36 phút downtime mỗi tháng, chi phí GPU bổ sung có thể được bù đắp bởi tổn thất kinh doanh giảm xuống.

Đây là sensitivity analysis dựa trên giả định, không phải số liệu thiệt hại thực tế của LogiX-VN.

### 8.6. Lessons from S2 Autoscaling

| Metric            | CPU-based policy | Queue-based policy |
| ----------------- | ---------------: | -----------------: |
| P95 waiting time  |            114 s |                3 s |
| Worker-seconds    |              197 |                300 |
| Late-task seconds |            83567 |                415 |
| Simulation cost   |          16910.4 |                383 |

Queue-based policy sử dụng nhiều worker-seconds hơn nhưng giảm đáng kể waiting time và late-task penalty.

Total simulation cost reduction:

`(16910.4 - 383) / 16910.4 × 100 = 97.74%`

Kết quả này cho thấy tối ưu chi phí hệ thống không đơn giản là giảm số lượng workers. Cần cân bằng resource consumption, latency và business impact.

Simulation cost là cost function của bài thực nghiệm S2, không phải chi phí USD thực tế của cloud infrastructure.

### 8.7. Final Design Decision

The baseline configuration of 1–2 dedicated Tesla T4 GPUs is selected.

Lý do:

- Tận dụng trực tiếp GPU benchmark từ S1.
- Đáp ứng capacity sizing cho tải giả định 1000 RPS.
- Duy trì ít nhất một warm inference replica.
- Kiểm soát GPU allocation cost.
- Sử dụng queue depth làm autoscaling signal dựa trên bài học từ S2.

High Availability là phương án nâng cấp khi downtime cost hoặc yêu cầu availability đủ lớn để biện minh cho việc cấp phát GPU bổ sung.

Trước khi production deployment, cần xác minh GPU pricing, serving throughput, end-to-end latency, actual traffic distribution và toàn bộ infrastructure cost.

## 9. Validation and Limitations

### 9.1. Automated Consistency Validation

Validation command:

`python run.py s3 check`

Result: **25/25 checks passed.**

| Validation category                 | Result |
| ----------------------------------- | ------ |
| Required design artifacts           | PASS   |
| Application and load assumptions    | PASS   |
| Replica sizing formulas             | PASS   |
| Little's Law calculations           | PASS   |
| Autoscaling signals                 | PASS   |
| S1 evidence consistency             | PASS   |
| S2 evidence consistency             | PASS   |
| Cost fields populated               | PASS   |
| Failure scenarios                   | PASS   |
| Manifest file requirements          | PASS   |
| Integer GPU allocation              | PASS   |
| Serving readiness probe declaration | PASS   |

The automated checker confirms that the submitted design satisfies all 25 reported consistency checks.

It does not independently prove production performance, availability, correctness of the cost model or architectural quality.

### 9.2. Measured Evidence vs. Design Assumptions

| Parameter                    | Value         | Evidence type      |
| ---------------------------- | ------------- | ------------------ |
| GPU inference throughput     | 1793.80 img/s | Measured in S1     |
| GPU benchmark cold start     | 0.283523 s    | Measured in S1     |
| W1 process speed-up          | 2.83x         | Measured in S2     |
| W2 thread speed-up           | 7.73x         | Measured in S2     |
| W3 async speed-up            | 8.20x         | Measured in S2     |
| Sharding imbalance           | 1.03x         | Measured in S2     |
| Queue-based P95 waiting time | 3 s           | S2 simulation      |
| CPU-based P95 waiting time   | 114 s         | S2 simulation      |
| Peak application traffic     | 1000 RPS      | Design assumption  |
| Average application traffic  | 250 RPS       | Design assumption  |
| End-to-end P95 SLO           | 200 ms        | Design target      |
| GPU serving capacity         | 1200 RPS      | Estimated from S1  |
| CPU and I/O tier capacities  | 400–600 RPS   | Design assumptions |
| GPU hourly cost              | $0.50         | Pricing assumption |

### 9.3. Production Validation Plan

Before production deployment, the following experiments should be performed:

| Test                          | Validation objective                             |
| ----------------------------- | ------------------------------------------------ |
| Baseline load test at 250 RPS | Validate normal serving capacity                 |
| Peak load test at 1000 RPS    | Validate throughput and P95 latency              |
| Burst load test at 3000 RPS   | Validate admission control and backpressure      |
| GPU cold start benchmark      | Measure complete Kubernetes pod startup time     |
| GPU worker termination test   | Validate task recovery and service degradation   |
| Duplicate task injection      | Validate idempotent result persistence           |
| Corrupted image test          | Validate input rejection and GPU protection      |
| Autoscaling test              | Validate queue thresholds and scaling behavior   |
| Cost measurement              | Compare estimated and actual infrastructure cost |

The primary acceptance target is an end-to-end P95 latency of 200 ms under the assumed normal and peak workloads, together with an acceptable request success rate.

### 9.4. Known Limitations

- Production workload assumptions have not been validated using real warehouse traffic.
- GPU capacity is derived from a controlled S1 benchmark rather than a deployed inference service.
- CPU and I/O serving capacities have not been benchmarked on the proposed application.
- S1 cold start does not represent complete Kubernetes pod startup.
- Kubernetes manifests are architectural artifacts and have not been deployed to a live cluster.
- Redis queue recovery, task acknowledgement and idempotent persistence require implementation.
- The baseline configuration does not provide continuous N+1 redundancy.
- GPU-only cost estimates exclude other infrastructure expenses.
- Passing the automated checker does not prove that the system achieves its production SLO.

## 10. Conclusion

LogiX-VN demonstrates how measured GPU performance, concurrency experiments, sharding correctness and autoscaling observations can inform the design of a scalable AI application.

The proposed architecture targets a 100x increase in users and a peak load of 1000 requests per second, using:

- Four independently scalable application tiers.
- Seven minimum replicas and twelve peak replicas.
- One to two dedicated Tesla T4 GPUs.
- Queue-based GPU autoscaling.
- Bounded queues and admission control.
- Failure recovery and idempotent task processing.
- An estimated baseline GPU cost of $450 per month.

The design passes all 25 automated consistency checks.

The selected architecture prioritizes cost efficiency, predictable inference capacity and recoverability while providing a clear upgrade path toward higher availability.

Production performance and reliability must be established through implementation, deployment, load testing and failure testing rather than inferred from the automated checker alone.
