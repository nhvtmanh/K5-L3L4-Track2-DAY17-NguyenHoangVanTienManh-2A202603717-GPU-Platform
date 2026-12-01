# S1 — GPU Pipeline Optimisation

## 1. Baseline

### Môi trường thực nghiệm

- GPU: NVIDIA Tesla T4 — 15 GiB VRAM.
- CPU: 2 vCPU (Google Colab).
- PyTorch: 2.14.1+cu130.
- CUDA Runtime: 13.0.
- Training batch size: 16.
- Inference batch size: 16.
- DataLoader workers: 0.

### Kết quả benchmark

| Metric               |      Baseline |
| -------------------- | ------------: |
| Training throughput  |  761.85 img/s |
| Training epoch time  |      13.126 s |
| Loss tail mean       |        1.8788 |
| Inference throughput | 1817.98 img/s |
| p50 latency          |      3.424 ms |
| p95 latency          |      4.212 ms |
| Cold start           |      0.1924 s |
| Prediction agreement |          100% |
| Valid                |          True |

### Phân tích profiling trước khi tối ưu

Kết quả profiling cho thấy:

- Waiting for data: 6.2 ms/step (median).
- Move + compute: 17.2 ms/step (median).

Thời gian chờ dữ liệu chiếm khoảng 26.5% tổng hai giá trị median trên. Quan sát timeline trong Perfetto cũng cho thấy các khoảng trống giữa những cụm hoạt động trên GPU stream.

Điều này cho thấy quá trình chuẩn bị dữ liệu là một hướng tối ưu đáng kiểm chứng, mặc dù chưa thể kết luận đây là nút thắt lớn nhất của toàn bộ pipeline.

## 2. Experiment 01 — DataLoader Workers

**Tag:** `workers-2`

### Bottleneck quan sát được

Profiler ghi nhận thời gian chờ batch dữ liệu tiếp theo là 6.2 ms. Đây là khoảng thời gian đáng kể trong mỗi training step.

### Nguyên nhân nghi ngờ

Trong `lab/s1/pipeline.py`, cấu hình `NUM_WORKERS = 0` khiến DataLoader thực hiện các thao tác đọc ảnh, resize, chuyển đổi tensor và normalization trong process chính.

Việc chuẩn bị dữ liệu không được thực hiện song song bởi các DataLoader worker riêng biệt, có thể khiến GPU phải chờ batch tiếp theo.

### Thay đổi dự kiến

Chỉ thay đổi một yếu tố: tăng `NUM_WORKERS` từ `0` lên `2`.

Không thay đổi batch size, model architecture, optimizer, precision hoặc các thành phần khác.

### Giả thuyết và kỳ vọng

Sử dụng hai DataLoader workers có thể giúp chuẩn bị trước các batch dữ liệu trong khi GPU đang xử lý batch hiện tại.

Kỳ vọng:

- Giảm thời gian chờ dữ liệu.
- Tăng training throughput.
- Giảm thời gian hoàn thành một epoch.
- Duy trì prediction agreement ≥ 98% và kết quả training hợp lệ.

### Rủi ro và đánh đổi

Google Colab hiện chỉ cung cấp 2 vCPU. Việc tạo thêm worker processes có thể phát sinh chi phí khởi tạo process, giao tiếp liên tiến trình, truyền batch và tranh chấp tài nguyên CPU.

Do đó, tăng số worker không đảm bảo chương trình sẽ chạy nhanh hơn. Cần kiểm chứng bằng benchmark thực tế.

### Kết quả thực nghiệm

Chưa thực hiện benchmark.

| Metric                       | Baseline | workers-2 | Thay đổi |
| ---------------------------- | -------: | --------: | -------: |
| Training throughput (img/s)  |   761.85 |       TBD |      TBD |
| Epoch time (s)               |   13.126 |       TBD |      TBD |
| Loss tail mean               |   1.8788 |       TBD |      TBD |
| Inference throughput (img/s) |  1817.98 |       TBD |      TBD |
| p95 latency (ms)             |    4.212 |       TBD |      TBD |
| Cold start (s)               |   0.1924 |       TBD |      TBD |
| Prediction agreement         |     100% |       TBD |      TBD |
| Valid                        |     True |       TBD |      TBD |

### Kết luận

Chưa kết luận. Sẽ đánh giá hiệu quả của thay đổi sau khi có kết quả benchmark `workers-2`.
