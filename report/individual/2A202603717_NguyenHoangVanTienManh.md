# Báo cáo cá nhân · Lab 17

## 1. Thông tin học viên

- Họ và tên: Nguyễn Hoàng Văn Tiến Mạnh
- MSSV: 2A202603717
- Lớp: L3
- Email: nhvtmanh@gmail.com
- Link repo bài nộp: https://github.com/nhvtmanh/K5-L3L4-Track2-DAY17-NguyenHoangVanTienManh-2A202603717-GPU-Platform
- Ngày học Day17 theo lịch lớp: 01/12/2026
- Môi trường S1 và laptop S2: S1 thực hiện trên Google Colab với GPU NVIDIA Tesla T4 (15 GiB VRAM), Linux, Python 3.13.16, PyTorch 2.14.1 và CUDA 13.0. S2 thực hiện trên laptop Windows 11 (AMD64), Python 3.14.8, CPU 12 logical cores, sử dụng 8 workers cho concurrency experiments.
- Nguồn S1: Sử dụng số đo thực nghiệm trên GPU Tesla T4 của phiên Google Colab cá nhân, không sử dụng fixture dự phòng. Lựa chọn Google Colab vì GPU trên laptop là NVIDIA RTX 3050 với 4 GB VRAM. Toàn bộ benchmark, profile summary và thông tin môi trường đã được chuyển về repository trên laptop để lưu trữ bằng chứng và phục vụ kiểm tra.

## 2. Tóm tắt cách làm

- CP1 — Environment Setup: Thiết lập môi trường Google Colab để thực nghiệm GPU và môi trường laptop để thực hiện các bài toán concurrency, parallelism.
- CP2 — GPU Optimization: Đo baseline, sử dụng profiler để xác định bottleneck, sau đó thực nghiệm ba phương án tối ưu: DataLoader workers, giảm đồng bộ CPU–GPU và AMP FP16. Lựa chọn loss-sync vì cải thiện training throughput 28,31% so với baseline.
- CP3 — Concurrency & Parallelism: Dự đoán hiệu năng trước khi đo, sửa lỗi multiprocessing với spawn, triển khai processes và async. Hoàn thành matrix 12/12 trường hợp và phân tích khả năng mở rộng bằng Amdahl's Law.
- CP4 — Sharding & Autoscaling: Sử dụng SHA256 và parcel ID để phân phối dữ liệu ổn định, xử lý đầy đủ 6.000 kiện hàng không mất hoặc trùng lặp, đạt imbalance 1,03. Triển khai queue-based autoscaling, giảm P95 waiting time từ 114 xuống 3 giây và giảm simulation cost 97,74%.
- CP5 — System Design: Sử dụng bằng chứng S1/S2 để thiết kế hệ thống LogiX-VN — Parcel Image Classification phục vụ 100 lần số người dùng, với peak traffic giả định 1.000 RPS. Hoàn thành capacity planning, kiến trúc, GPU allocation, Kubernetes manifests, failure scenarios và cost analysis. S3 checker đạt 25/25 kiểm tra.

Trạng thái: Đã hoàn thành phần thực nghiệm và thiết kế của CP1–CP5. Đang hoàn thiện báo cáo và kiểm tra bài nộp cuối cùng.

Giới hạn bằng chứng: S1 và S2 sử dụng số liệu thực nghiệm cá nhân. Các thông số tải, production capacity và chi phí trong S3 là giả định thiết kế. Kiến trúc Kubernetes chưa được triển khai thực tế, chưa xác minh production SLO và kết quả hidden grader.

## 3. Kết quả và bằng chứng

### S1 — GPU

#### Tài liệu và kết quả tổng hợp

- [STACK.md](../../submission/s1/STACK.md): Phân tích GPU software stack và môi trường thực nghiệm.
- [OPTIMISE.md](../../submission/s1/OPTIMISE.md): Phân tích bottleneck và kết quả các phương án tối ưu.
- [s1.json](../../results/s1.json): Kết quả export của tag được lựa chọn.
- [env.json](../../results/env.json): Thông tin môi trường GPU.

#### Kết quả benchmark

| Tag         | Training throughput (img/s) | Inference throughput (img/s) | P95 inference (ms) | Evidence                                           |
| ----------- | --------------------------: | ---------------------------: | -----------------: | -------------------------------------------------- |
| `baseline`  |                      761.85 |                      1817.98 |              4.212 | [Benchmark](../../results/s1/bench_baseline.json)  |
| `workers-2` |                      750.26 |                      1657.23 |              9.505 | [Benchmark](../../results/s1/bench_workers-2.json) |
| `loss-sync` |                      977.49 |                      1793.80 |              3.891 | [Benchmark](../../results/s1/bench_loss-sync.json) |
| `amp-fp16`  |                      828.68 |                      1794.71 |              3.928 | [Benchmark](../../results/s1/bench_amp-fp16.json)  |

Profile evidence: [profile_baseline_summary.json](../../results/s1/profile_baseline_summary.json).

#### Tag được lựa chọn và export

Tag: `loss-sync`.

- Training throughput: 977.49 img/s.
- Training speed-up: 1.283x.
- Training throughput improvement: 28.31%.
- Inference throughput: 1793.80 img/s.
- P95 inference latency: 3.891 ms.
- Prediction agreement: 100%.
- Inference batch size: 16.
- Cold start: 0.283523 s.

#### Các thay đổi không giúp ích

- `workers-2`: Training throughput giảm từ 761.85 xuống 750.26 img/s. P95 inference latency tăng từ 4.212 lên 9.505 ms.
- `amp-fp16`: Training throughput giảm từ 977.49 xuống 828.68 img/s so với `loss-sync`, tương đương giảm khoảng 15.22%.

Các thay đổi không mang lại hiệu quả được giữ lại dưới dạng benchmark evidence để phân tích và so sánh.

Phân tích chi tiết tại [OPTIMISE.md](../../submission/s1/OPTIMISE.md).

S1 sử dụng GPU Tesla T4 thực tế trên Google Colab, không sử dụng fixture dự phòng.

### S2 — Cụm worker

#### Tài liệu và kết quả tổng hợp

- [predictions.yaml](../../submission/s2/predictions.yaml): Chín dự đoán ban đầu với 8 workers.
- [FINDINGS.md](../../submission/s2/FINDINGS.md): Phân tích dự đoán, số đo, scaling, sharding và autoscaling.
- [s2.json](../../results/s2.json): Kết quả tổng hợp S2.
- [local.json](../../results/local.json): Thông tin môi trường laptop.

Commit lưu prediction trước matrix: `TODO_DIEN_COMMIT_HASH`.

File predictions được lưu và commit trước khi chạy matrix, giữ nguyên sau khi thực nghiệm.

#### Concurrency và Parallelism

Matrix hoàn thành đầy đủ 12/12 trường hợp.

| Workload                   | Threads | Processes | Async |
| -------------------------- | ------: | --------: | ----: |
| W1 — Pure Python CPU-bound |   1.00x |     2.83x | 0.90x |
| W2 — Native checksum       |   7.73x |     2.53x | 1.00x |
| W3 — Remote I/O            |   8.85x |     5.91x | 8.20x |

Evidence: [matrix.json](../../results/s2/matrix.json).

#### Spawn và Executor Implementation

- [demo_spawn.py](../../lab/s2/demo_spawn.py): Sửa lỗi multiprocessing spawn.
- [executors.py](../../lab/s2/executors.py): Triển khai process executor và bounded async concurrency.

Lệnh kiểm tra:

```bash
python run.py s2 spawn
python run.py s2 matrix
```

Kết quả: Spawn chạy thành công và matrix đạt 12/12 trường hợp.

#### Scaling và Amdahl's Law

Lệnh thực nghiệm:

```bash
python run.py s2 scale --w w1 --mode processes --ns 1,2,4,8
```

| Processes | Speed-up | Efficiency |
| --------- | -------: | ---------: |
| 1         |    1.00x |       100% |
| 2         |    1.84x |        92% |
| 4         |    2.91x |        73% |
| 8         |    3.23x |        40% |

Evidence:

- [scale_w1_processes.json](../../results/s2/scale_w1_processes.json).
- [Amdahl analysis trong FINDINGS.md](../../submission/s2/FINDINGS.md).

#### Sharding

| Metric                 | Result |
| ---------------------- | -----: |
| Total parcels          |   6000 |
| Processed exactly once |   6000 |
| Duplicate parcels      |      0 |
| Missing parcels        |      0 |
| Load imbalance         |  1.03x |

Sharding đáp ứng yêu cầu không mất hoặc trùng kiện hàng và load imbalance không vượt quá 1.25.

Evidence:

- [shard.py](../../lab/s2/shard.py).
- [shard.json](../../results/s2/shard.json).

Lệnh kiểm tra:

```bash
python run.py s2 shard
```

#### Autoscaling

| Metric            | CPU Policy | Queue Policy |
| ----------------- | ---------: | -----------: |
| P95 waiting time  |      114 s |          3 s |
| Worker-seconds    |        197 |          300 |
| Late-task seconds |      83567 |          415 |
| Simulation cost   |    16910.4 |          383 |

Queue-based policy:

- Giảm P95 waiting time khoảng 97.37%.
- Giảm simulation cost khoảng 97.74%.
- Tăng worker-seconds từ 197 lên 300 để giảm backlog và late-task penalty.

Simulation cost là cost function của bài thực nghiệm, không phải chi phí USD thực tế.

Evidence:

- [policy.py](../../lab/s2/policy.py).
- [autoscale_cpu_sim.json](../../results/s2/autoscale_cpu_sim.json).
- [autoscale_queue_sim.json](../../results/s2/autoscale_queue_sim.json).
- [autoscale_queue_live.json](../../results/s2/autoscale_queue_live.json).

Lệnh thực nghiệm:

```bash
python run.py s2 autoscale --policy cpu
python run.py s2 autoscale --policy queue
python run.py s2 autoscale --policy queue --live
python run.py s2 export
```

Kết quả tổng hợp cuối cùng: [s2.json](../../results/s2.json).

Phân tích chi tiết tại [FINDINGS.md](../../submission/s2/FINDINGS.md).

### S3 — Thiết kế scale

#### Ứng dụng được lựa chọn

**LogiX-VN — Parcel Image Classification.**

Hệ thống AI phân loại ảnh kiện hàng bằng ResNet18, được thiết kế để mở rộng từ một người dùng lên 100 người dùng hoặc camera stations.

#### Tài liệu thiết kế

- [design.yaml](../../submission/s3/design.yaml): Machine-readable design, capacity sizing, evidence, cost và failure modes.
- [DESIGN.md](../../submission/s3/DESIGN.md): Kiến trúc hệ thống, phân tích và giải thích các quyết định kỹ thuật.

#### Thông số thiết kế chính

| Parameter                        |       Value |
| -------------------------------- | ----------: |
| Current users                    |           1 |
| Target users                     |         100 |
| Scaling factor                   |        100x |
| Peak traffic                     |    1000 RPS |
| Average traffic                  |     250 RPS |
| P95 latency SLO                  |      200 ms |
| Application tiers                |           4 |
| Minimum replicas                 |           7 |
| Peak replicas                    |          12 |
| Minimum GPUs                     |           1 |
| Peak GPUs                        |           2 |
| GPU type                         |    Tesla T4 |
| GPU sharing                      |   Dedicated |
| Minimum GPU-hours/day            |          24 |
| Peak GPU-hours/day               |          48 |
| Estimated GPU-hours/day          |          30 |
| Estimated GPU cost/day           |         $15 |
| Estimated GPU cost/month         |        $450 |
| Estimated GPU cost/1000 requests | $0.00069444 |
| Failure scenarios                |           5 |
| Automated consistency checks     |  25/25 PASS |

#### Replica Sizing

| Tier                | Min replicas | Peak replicas | Scaling signal  |
| ------------------- | -----------: | ------------: | --------------- |
| API Gateway         |            2 |             3 | Concurrency     |
| Image Preprocessing |            2 |             4 | CPU utilization |
| GPU Inference       |            1 |             2 | Queue depth     |
| Result Service      |            2 |             3 | Concurrency     |
| Total               |            7 |            12 |                 |

#### Evidence sử dụng từ S1 và S2

| Evidence                         |         Value |
| -------------------------------- | ------------: |
| S1 GPU inference throughput      | 1793.80 img/s |
| S1 GPU benchmark cold start      |    0.283523 s |
| S2 W1 Processes speed-up         |         2.83x |
| S2 W2 Threads speed-up           |         7.73x |
| S2 W3 Async speed-up             |         8.20x |
| S2 Sharding imbalance            |         1.03x |
| S2 CPU policy P95 waiting time   |         114 s |
| S2 Queue policy P95 waiting time |           3 s |
| S2 Autoscaling cost reduction    |        97.74% |

Nguồn:

- [results/s1.json](../../results/s1.json).
- [results/s2.json](../../results/s2.json).

#### Vị trí trả lời tám câu hỏi bắt buộc

| Câu hỏi            | Vị trí trong DESIGN.md                            |
| ------------------ | ------------------------------------------------- |
| 1. Ứng dụng và tải | Section 1 — Application and Load Assumptions      |
| 2. Nút thắt        | Section 2 — Workload and Bottleneck Analysis      |
| 3. Sizing          | Section 3 — Capacity Planning                     |
| 4. Kiến trúc       | Section 4 — System Architecture                   |
| 5. GPU             | Section 5 — GPU Resource Allocation               |
| 6. Manifest        | Section 6 — Kubernetes Manifests                  |
| 7. Hỏng hóc        | Section 7 — Failure Scenarios and Fault Tolerance |
| 8. Chi phí         | Section 8 — Cost Analysis and Trade-offs          |

#### Kubernetes Manifests

| Manifest                                                               | Mục đích                                                    |
| ---------------------------------------------------------------------- | ----------------------------------------------------------- |
| [deployment.yaml](../../submission/s3/manifests/deployment.yaml)       | GPU inference deployment, GPU allocation và model readiness |
| [service.yaml](../../submission/s3/manifests/service.yaml)             | Internal service discovery                                  |
| [scaledobject.yaml](../../submission/s3/manifests/scaledobject.yaml)   | KEDA queue-based autoscaling và Redis authentication        |
| [resourcequota.yaml](../../submission/s3/manifests/resourcequota.yaml) | Namespace và GPU resource quota                             |

#### Failure Scenarios

Thiết kế bao gồm năm tình huống lỗi:

1. GPU Out-of-Memory hoặc CUDA execution failure.
2. Inference queue overload.
3. Worker failure during parcel classification.
4. Model loading hoặc warm-up failure.
5. Corrupted hoặc unsupported parcel images.

Mỗi tình huống có cơ chế detection, response và recovery được mô tả trong [DESIGN.md](../../submission/s3/DESIGN.md).

#### Kết quả tự kiểm

```bash
python run.py s3 check
```

Kết quả:

```text
25/25 checks pass
```

#### Giới hạn bằng chứng

- S3 sử dụng số liệu thực nghiệm S1/S2 kết hợp với các giả định thiết kế.
- Peak traffic, production capacity, latency budget và GPU pricing chưa được xác minh trên production.
- Kubernetes manifests chưa được triển khai trên cluster thực tế.
- Chưa xác minh end-to-end production SLO và continuous high availability.
- Chi phí được tính theo GPU-only cost, chưa bao gồm toàn bộ infrastructure.
- Checker xác nhận 25/25 consistency checks, không thay thế đánh giá kiến trúc của TA.
- Chưa xác minh kết quả hidden grader.

## 4. Quyết định kỹ thuật

- **GPU Optimization:** Chọn `loss-sync` vì giảm đồng bộ CPU–GPU không cần thiết, tăng training throughput từ 761.85 lên 977.49 img/s (+28.31%) và giữ prediction agreement 100%. Commit: `d2cfa13`.
- **Concurrency:** Sử dụng processes cho Python CPU-bound (2.83x), threads cho native checksum (7.73x) và async cho network I/O (8.20x).
- **Sharding:** Sử dụng SHA256 kết hợp parcel ID để đảm bảo hash ổn định giữa các process, không mất hoặc trùng kiện hàng, đạt imbalance 1.03.
- **Autoscaling:** Chọn queue-based policy thay cho CPU-based policy, giảm P95 waiting time từ 114 xuống 3 giây và simulation cost giảm 97.74%.
- **System Design:** Chọn 1–2 dedicated Tesla T4 GPUs để cân bằng serving capacity, latency và chi phí.

## 5. Khó khăn và cách xử lý

| Khó khăn                                          | Cách xử lý                                                   | Kết quả                                        |
| ------------------------------------------------- | ------------------------------------------------------------ | ---------------------------------------------- |
| Multiprocessing spawn khởi tạo process không đúng | Sử dụng module-level function và `if __name__ == "__main__"` | Spawn chạy thành công                          |
| Process executor gặp PicklingError                | Thay lambda bằng module-level function                       | Matrix đạt 12/12                               |
| Async executor chưa được triển khai               | Sử dụng asyncio.gather và Semaphore                          | Async hoạt động và giữ thứ tự kết quả          |
| Sharding bị mất và trùng kiện hàng                | Thay built-in hash bằng SHA256                               | Không mất hoặc trùng kiện                      |
| Sharding phân bố tải không đều                    | Thay depot key bằng parcel ID                                | Imbalance giảm xuống 1.03                      |
| CPU-based autoscaling không phản ánh backlog      | Triển khai queue-based policy                                | P95 wait giảm từ 114 xuống 3 giây              |
| Tối ưu GPU không phải lúc nào cũng hiệu quả       | Benchmark từng thay đổi và so sánh số liệu                   | Chọn loss-sync thay vì workers-2 hoặc AMP FP16 |

## 6. Tự đánh giá

| Checkpoint                      | Kết quả                                          | Trạng thái |
| ------------------------------- | ------------------------------------------------ | ---------- |
| CP1 — Environment Setup         | Hoàn thành môi trường GPU và laptop              | DONE       |
| CP2 — GPU Optimization          | Baseline và 3 lượt tối ưu hợp lệ                 | DONE       |
| CP3 — Concurrency & Parallelism | Matrix 12/12, hoàn thành Amdahl analysis         | DONE       |
| CP4 — Sharding & Autoscaling    | 6000/6000 kiện, imbalance 1.03, cost giảm 97.74% | DONE       |
| CP5 — System Design             | Hoàn thành 8 câu hỏi và 4 manifests              | DONE       |

## 7. Tài liệu tham khảo

- [Lab 17 — GPU Optimization](../../docs/s1-gpu.md): Hướng dẫn benchmark và tối ưu GPU.
- [Lab 17 — Worker Cluster](../../docs/s2-cluster.md): Concurrency, multiprocessing, sharding và autoscaling.
- [Lab 17 — System Design](../../docs/s3-design.md): Capacity planning, kiến trúc và GPU resource allocation.
- [CHECKPOINTS.md](../../CHECKPOINTS.md): Yêu cầu CP1–CP5.
- [SUBMISSION.md](../../SUBMISSION.md): Quy định và deliverables nộp bài.
