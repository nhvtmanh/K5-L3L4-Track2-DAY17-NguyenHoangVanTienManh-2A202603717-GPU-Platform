# S2 — Findings

## 1. Experimental Environment

| Parameter                    | Value      |
| ---------------------------- | ---------- |
| Operating System             | Windows 11 |
| Python                       | 3.14.8     |
| Logical CPUs                 | 12         |
| Number of workers            | 8          |
| Multiprocessing start method | spawn      |
| Matrix completion            | 12/12      |

Evidence:

- `results/local.json`
- `submission/s2/predictions.yaml`
- `results/s2/matrix.json`

## 2. Predictions vs Actual Results

Speed-up được tính bằng thời gian thực thi tuần tự chia cho thời gian thực thi của mô hình concurrency tương ứng.

| Workload         | Mode      | Predicted | Actual | Difference |
| ---------------- | --------- | --------: | -----: | ---------: |
| W1 — Route cost  | Threads   |     0.90x |  1.00x |      +0.10 |
| W1 — Route cost  | Processes |     5.00x |  2.83x |      -2.17 |
| W1 — Route cost  | Async     |     0.95x |  0.90x |      -0.05 |
| W2 — Checksum    | Threads   |     4.00x |  7.73x |      +3.73 |
| W2 — Checksum    | Processes |     2.50x |  2.53x |      +0.03 |
| W2 — Checksum    | Async     |     0.95x |  1.00x |      +0.05 |
| W3 — Remote call | Threads   |     7.00x |  8.85x |      +1.85 |
| W3 — Remote call | Processes |     5.50x |  5.91x |      +0.41 |
| W3 — Remote call | Async     |     7.50x |  8.20x |      +0.70 |

Các dự đoán ban đầu được commit trước khi chạy benchmark matrix và không thay đổi sau khi đo.

### 2.1. W1 — Pure Python CPU-bound

| Mode       | Execution time | Speed-up |
| ---------- | -------------: | -------: |
| Sequential |         1.98 s |    1.00x |
| Threads    |         1.97 s |    1.00x |
| Processes  |         0.70 s |    2.83x |
| Async      |         2.20 s |    0.90x |

Threads không mang lại cải thiện đáng kể, phù hợp với giới hạn của Global Interpreter Lock (GIL) đối với Python thuần khi GIL được bật.

Processes cho phép nhiều Python interpreter thực thi song song. Tuy nhiên, speed-up thực tế chỉ đạt 2.83x thay vì 5.00x như dự đoán.

Các nguyên nhân tiềm năng bao gồm:

- Chi phí khởi tạo process bằng spawn.
- Serialization và deserialization.
- Inter-process communication (IPC).
- Scheduling overhead.
- Giới hạn tài nguyên CPU.

Async không mang lại lợi ích vì workload chủ yếu thực hiện tính toán CPU thay vì chờ I/O.

Kết luận: Processes là mô hình hiệu quả nhất cho W1 trong các cấu hình đã đo.

### 2.2. W2 — Native Library CPU-bound

| Mode       | Execution time | Speed-up |
| ---------- | -------------: | -------: |
| Sequential |         1.28 s |    1.00x |
| Threads    |         0.17 s |    7.73x |
| Processes  |         0.51 s |    2.53x |
| Async      |         1.28 s |    1.00x |

Threads đạt speed-up 7.73x, cao hơn đáng kể so với dự đoán 4.00x.

Hashlib có thể giải phóng GIL khi thực hiện hashing trên khối dữ liệu đủ lớn. Điều này cho phép các thread thực hiện tính toán native song song mà không chịu chi phí khởi tạo process riêng.

Processes đạt 2.53x, gần với dự đoán 2.50x. Mặc dù có khả năng tính toán song song, multiprocessing phát sinh chi phí bổ sung so với threading.

Async không trực tiếp tăng tốc các phép tính CPU-bound.

Kết luận: Threads là mô hình hiệu quả nhất cho W2.

### 2.3. W3 — HTTP I/O-bound

| Mode       | Execution time | Speed-up |
| ---------- | -------------: | -------: |
| Sequential |         7.31 s |    1.00x |
| Threads    |         0.83 s |    8.85x |
| Processes  |         1.24 s |    5.91x |
| Async      |         0.89 s |    8.20x |

Threads và Async đều vượt dự đoán ban đầu.

Workload chủ yếu chờ phản hồi từ HTTP server, vì vậy nhiều request có thể được xử lý đồng thời thay vì chờ tuần tự.

Processes cũng cải thiện hiệu năng nhưng phát sinh chi phí process startup và IPC không cần thiết đối với một workload chủ yếu chờ I/O.

Speed-up của Threads và Async vượt 8x trong lần đo này. Kết quả có thể chịu ảnh hưởng của biến động thời gian phản hồi, scheduling và overhead giữa các chế độ thực thi. Chưa đủ bằng chứng để kết luận rằng hệ thống có khả năng tăng tốc vượt tuyến tính một cách ổn định.

Kết luận: Threads nhanh nhất trong lần đo hiện tại. Async cũng là lựa chọn phù hợp cho I/O-bound workload vì có thể quản lý concurrency mà không cần một thread riêng cho mỗi tác vụ.

### 2.4. Implementation Issues

**Spawn**

Process con import lại module và thực thi code khởi tạo process pool, dẫn đến BrokenProcessPool.

Giải pháp: Đưa logic khởi tạo vào main() và bảo vệ bằng `if __name__ == "__main__"`.

**Pickling**

ProcessPoolExecutor không thể pickle lambda được định nghĩa cục bộ bên trong run_processes().

Giải pháp: Sử dụng module-level helper function và truyền callable cùng task arguments cho process con.

**Async**

Triển khai run_async() bằng asyncio.Semaphore để giới hạn số tác vụ đang thực thi đồng thời và asyncio.gather() để giữ đúng thứ tự kết quả.

Sau khi sửa, benchmark matrix chạy thành công 12/12 trường hợp.

## 3. Scaling Experiment and Amdahl's Law

Workload: W1 — Route cost.

Execution mode: Processes.

Evidence: `results/s2/scale_w1_processes.json`.

### 3.1. Measured Results

| Workers | Execution time (s) | Speed-up | Efficiency |
| ------: | -----------------: | -------: | ---------: |
|       1 |             2.2093 |    1.00x |       100% |
|       2 |             1.1979 |    1.84x |        92% |
|       4 |             0.7593 |    2.91x |        73% |
|       8 |             0.6844 |    3.23x |        40% |

Speed-up:

`S(n) = T(1) / T(n)`

Parallel efficiency:

`E(n) = S(n) / n`

### 3.2. Amdahl's Law

Mô hình Amdahl:

`S(n) = 1 / (s + (1 - s) / n)`

Trong đó:

- n: số lượng workers.
- s: tỷ lệ tuần tự hiệu dụng.
- 1 - s: tỷ lệ có thể song song hóa.

Để fit s, sử dụng Least Squares trên thời gian thực thi chuẩn hóa:

`T(n) / T(1) = 1/n + s * (1 - 1/n)`

**Fitted results:**

- Effective serial fraction: s = 0.160359 (16.04%).
- Parallel fraction: 1 - s = 0.839641 (83.96%).
- Theoretical maximum speed-up: S(max) = 1/s = 6.24x.

| Workers | Measured speed-up | Amdahl fitted speed-up |
| ------: | ----------------: | ---------------------: |
|       1 |            1.000x |                 1.000x |
|       2 |            1.844x |                 1.724x |
|       4 |            2.910x |                 2.701x |
|       8 |            3.228x |                 3.769x |

Mô hình Amdahl dự đoán speed-up tối đa khoảng 6.24x khi số lượng workers tiến tới vô hạn.

Tuy nhiên, đây là giới hạn lý thuyết của mô hình đã fit, không phải kết quả được xác nhận bằng thực nghiệm.

Sự chênh lệch giữa đường cong thực tế và mô hình cho thấy các overhead có thể thay đổi theo số lượng workers, trong khi mô hình Amdahl giả định serial fraction không đổi.

### 3.3. Interpretation

Kết quả fit cho thấy một phần đáng kể thời gian thực thi không giảm tỷ lệ thuận với số lượng workers.

Giá trị s là effective serial fraction, không nhất thiết là tỷ lệ source code thực thi tuần tự. Nó còn có thể phản ánh process startup, IPC, serialization và các overhead khác.

Khi tăng số workers từ 4 lên 8, thời gian xử lý chỉ giảm từ khoảng 0.7593 s xuống 0.6844 s, trong khi parallel efficiency giảm từ 73% xuống 40%.

Đây là hiện tượng diminishing returns.

Việc tăng số workers không phải lúc nào cũng mang lại lợi ích tương xứng với lượng tài nguyên bổ sung.

### 3.4. Production Implications

- Sử dụng processes cho Python thuần CPU-bound workload.
- Ưu tiên threads khi native libraries có thể giải phóng GIL.
- Sử dụng async hoặc threads cho I/O-bound workload.
- Lựa chọn số workers dựa trên benchmark, latency requirements và resource cost.
- Không giả định throughput luôn tăng tuyến tính khi thêm workers.

## 4. Worker Cluster and Sharding

### 4.1. Initial Problems

Implementation ban đầu có hai lỗi độc lập:

- Sử dụng Python hash() đối với chuỗi, khiến sharding assignment không nhất quán giữa các process sử dụng spawn.
- Sử dụng depot ID làm sharding key, khiến các kho có nhiều kiện hàng tạo ra hot shards và mất cân bằng tải.

### 4.2. Implemented Solutions

- Thay thế hash() bằng SHA256 để tạo deterministic hash.
- Sử dụng toàn bộ parcel ID làm sharding key thay vì depot ID.
- Ánh xạ hash thành worker rank bằng phép modulo.

### 4.3. Experimental Results

| Metric         | Initial | Stable Hash | Final |
| -------------- | ------: | ----------: | ----: |
| Processed once |    2667 |        6000 |  6000 |
| Duplicates     |    2761 |           0 |     0 |
| Missing        |     572 |           0 |     0 |
| Load imbalance |   2.84x |       2.62x | 1.03x |

Final worker distribution:

| Worker | Parcels |
| ------ | ------: |
| Rank 0 |    1513 |
| Rank 1 |    1485 |
| Rank 2 |    1464 |
| Rank 3 |    1538 |
| Total  |    6000 |

Stable hashing giải quyết data correctness nhưng chưa giải quyết được load imbalance. Việc sử dụng parcel-level sharding giúp phân phối workload tương đối đồng đều giữa bốn workers.

Kết quả cuối cùng: 6000 kiện hàng được xử lý đúng một lần, không trùng lặp, không mất dữ liệu và imbalance chỉ còn 1.03x.

Evidence: `results/s2/shard.json`.

## 5. Autoscaling Policy Comparison

### 5.1. Experimental Configuration

- Trace seed: 1521.
- Cold start: 0.283522762 seconds.
- Decision interval: 5 seconds.
- Minimum workers: 1.
- Maximum workers: 16.
- Waiting SLO: 2 seconds.
- Workload: I/O-bound.

Cold start được lấy từ `results/s1.json`.

### 5.2. CPU-based Policy

CPU-based policy sử dụng CPU utilization để quyết định số lượng workers.

Trong thực nghiệm, CPU utilization không vượt quá 15% dù backlog tăng mạnh. Policy không scale-up và chỉ duy trì một worker.

Nguyên nhân là workload chủ yếu chờ I/O, nên CPU utilization không phản ánh đầy đủ nhu cầu xử lý.

### 5.3. Queue-based Policy

Queue-based policy sử dụng các tín hiệu:

- Queue length.
- Running tasks.
- Estimated arrival rate.
- Worker processing capacity.
- Ready và starting workers.
- Cold start duration.

Policy tăng worker khi phát hiện thiếu capacity, đồng thời sử dụng scale-down stabilization để hạn chế cold start lặp lại.

### 5.4. Simulation Results

| Metric             | CPU Policy | Queue Policy |
| ------------------ | ---------: | -----------: |
| Served tasks       |       1550 |         1550 |
| Peak queue         |        952 |          126 |
| P95 waiting time   |    114.0 s |        3.0 s |
| SLO violation rate |     90.97% |       24.77% |
| Worker-seconds     |        197 |          300 |
| Late task seconds  |      83567 |          415 |
| Scale changes      |          0 |            6 |
| Total cost         |    16910.4 |        383.0 |

Cost function:

`Cost = WorkerSeconds + 0.2 * LateTaskSeconds`

CPU policy:

`197 + 0.2 * 83567 = 16910.4`

Queue policy:

`300 + 0.2 * 415 = 383.0`

Queue-based policy đạt:

- Giảm P95 waiting time 97.37%.
- Giảm total cost 97.74%.
- Giảm peak queue khoảng 86.76%.
- Tăng worker-seconds 52.28%.

Mặc dù sử dụng nhiều tài nguyên hơn, Queue-based policy giảm đáng kể SLO penalty và tổng chi phí.

Evidence:

- `results/s2/autoscale_cpu_sim.json`
- `results/s2/autoscale_queue_sim.json`

### 5.5. Live Autoscaling

Queue-based policy được kiểm chứng bằng worker processes thực tế trong 60 giây.

| Metric             | Live result |
| ------------------ | ----------: |
| P95 waiting time   |       5.0 s |
| Worker-seconds     |         210 |
| Peak queue         |         174 |
| Peak ready workers |           7 |
| Queue cleared at   |        51 s |

Live experiment xác nhận worker có thể được khởi tạo, trải qua cold start, chuyển sang Ready và tiếp nhận workload.

Queue tăng lên 174 tasks tại giây 42, sau đó giảm về 0 tại giây 51 khi hệ thống đạt 7 ready workers.

### 5.6. Limitations and Production Implications

Queue-based policy cải thiện đáng kể hiệu năng và tổng chi phí trên trace thực nghiệm hiện tại. Tuy nhiên:

- P95 waiting time vẫn vượt SLO 2 giây.
- Arrival rate chỉ được ước lượng từ observation.
- Scale-down quá nhanh có thể khiến hệ thống phải scale-up trở lại.
- Policy chưa được xác minh trên hidden seeds với cold start từ 10 đến 40 giây.
- Simulation và live experiment không hoàn toàn tương đương về thời lượng và workload.

Trong production, autoscaling metric cần phản ánh bottleneck thực tế của hệ thống. Với I/O-bound workloads, queue length, arrival rate và service capacity có thể hữu ích hơn CPU utilization đơn thuần.

Việc tối ưu autoscaling cần cân bằng resource cost, waiting latency, cold start và SLO penalty.

## 6. Conclusion

CP3 cho thấy lựa chọn execution model cần dựa trên bản chất workload.

Processes phù hợp nhất với W1, Threads phù hợp nhất với W2, trong khi Threads và Async đều hiệu quả với W3.

Scaling experiment cũng cho thấy tăng số lượng workers không đảm bảo tăng hiệu năng tuyến tính. Cần cân bằng giữa throughput, latency, parallel efficiency và chi phí tài nguyên.
