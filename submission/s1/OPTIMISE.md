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

- Tag: `workers-2`
- Commit: `8105bd0`
- Pipeline SHA: `65dcbf5c316b1cb3`
- Evidence: `results/s1/bench_workers-2.json`

| Metric                       | Baseline | workers-2 |  Thay đổi |
| ---------------------------- | -------: | --------: | --------: |
| Training throughput (img/s)  |   761.85 |    750.26 |    -1.52% |
| Epoch time (s)               |   13.126 |    13.329 |    +1.54% |
| Loss tail mean               |   1.8788 |    1.8484 |    -1.62% |
| Inference throughput (img/s) |  1817.98 |   1657.23 |    -8.84% |
| p50 latency (ms)             |    3.424 |     5.416 |   +58.18% |
| p95 latency (ms)             |    4.212 |     9.505 |  +125.65% |
| Cold start (s)               |   0.1924 |    0.2582 |   +34.20% |
| Prediction agreement         |     100% |      100% | Không đổi |
| Valid                        |     True |      True |      PASS |

### Phân tích kết quả

Trái với kỳ vọng ban đầu, tăng NUM_WORKERS từ 0 lên 2 không cải thiện hiệu năng trong lượt đo này.

Training throughput giảm 1.52%, trong khi inference throughput giảm 8.84%. Đặc biệt, p95 latency tăng từ 4.212 ms lên 9.505 ms.

Môi trường Google Colab chỉ có 2 vCPU. Hai DataLoader workers cùng process chính có thể gây tranh chấp tài nguyên CPU. Ngoài ra, chi phí khởi tạo process, giao tiếp liên tiến trình và truyền batch có thể làm giảm lợi ích của việc chuẩn bị dữ liệu song song.

Đây là các giả thuyết giải thích kết quả, chưa được xác minh riêng bằng profiling. Mức giảm nhỏ của training throughput cũng có thể chịu ảnh hưởng bởi biến động tài nguyên trên Colab.

Prediction agreement vẫn đạt 100% và benchmark trả về valid = true, do đó thí nghiệm đáp ứng yêu cầu về tính đúng đắn.

### Kết luận

- Thí nghiệm hợp lệ nhưng không mang lại cải thiện hiệu năng.
- Không lựa chọn NUM_WORKERS = 2 cho cấu hình tối ưu tiếp theo.
- Hoàn nguyên NUM_WORKERS về 0 trước khi thử nghiệm yếu tố khác.
- Giữ lại benchmark và commit của thí nghiệm làm bằng chứng về một thay đổi không hiệu quả.

Bài học: tăng mức độ song song không đồng nghĩa với tăng hiệu năng. Cần cân nhắc tài nguyên phần cứng, concurrency overhead và sử dụng benchmark thực tế để kiểm chứng.

## 3. Experiment 02 — Reduce CPU–GPU Synchronization

**Tag:** `loss-sync`

### Bottleneck quan sát được

Baseline profiling ghi nhận thời gian move + compute là 17.2 ms/step (median).

Khi kiểm tra training loop trong pipeline.py, tôi nhận thấy loss.item() được gọi tại mỗi training step, tương ứng với 625 lần trong một epoch.

### Nguyên nhân nghi ngờ

Phương thức loss.item() yêu cầu lấy giá trị scalar từ GPU về CPU, tạo ra điểm đồng bộ giữa CPU và GPU. Việc đồng bộ liên tục có thể hạn chế khả năng thực thi bất đồng bộ của CUDA.

Profiler hiện tại chưa tách riêng chi phí của loss.item(), vì vậy đây là giả thuyết cần kiểm chứng.

### Thay đổi dự kiến

Lưu các loss tensor đã detach và trì hoãn việc chuyển chúng về CPU. Chỉ thực hiện đồng bộ khi cần ghi log hoặc trả về kết quả cuối epoch.

Giữ nguyên contract train_one_epoch() trả về list[float].

Không thay đổi batch size, DataLoader workers, optimizer, model hoặc precision.

### Kỳ vọng

- Giảm số lần đồng bộ CPU–GPU.
- Tăng training throughput.
- Giảm epoch time.
- Duy trì prediction agreement và tính hợp lệ của benchmark.

### Rủi ro

Việc lưu loss tensor có thể làm tăng mức sử dụng bộ nhớ GPU. Cần sử dụng detach() để tránh giữ lại computational graph.

Các thao tác đồng bộ khác trong pipeline có thể khiến mức cải thiện thấp hơn kỳ vọng.

### Kết quả thực nghiệm

- Tag: `loss-sync`
- Commit: `d2cfa13`
- Pipeline SHA: `f64eded24e09b72b`
- Evidence: `results/s1/bench_loss-sync.json`

| Metric                       | Baseline | loss-sync |  Thay đổi |
| ---------------------------- | -------: | --------: | --------: |
| Training throughput (img/s)  |   761.85 |    977.49 |   +28.31% |
| Epoch time (s)               |   13.126 |    10.230 |   -22.06% |
| Loss tail mean               |   1.8788 |    1.8716 |    -0.38% |
| Inference throughput (img/s) |  1817.98 |   1793.80 |    -1.33% |
| p50 latency (ms)             |    3.424 |     3.443 |    +0.57% |
| p95 latency (ms)             |    4.212 |     3.891 |    -7.64% |
| Cold start (s)               |   0.1924 |    0.2835 |   +47.37% |
| Prediction agreement         |     100% |      100% | Không đổi |
| Valid                        |     True |      True |      PASS |

### Phân tích kết quả

Kết quả phù hợp với giả thuyết ban đầu. Training throughput tăng 28.31%, trong khi thời gian hoàn thành một epoch giảm 22.06%.

Thay vì gọi loss.item() tại mỗi training step, pipeline lưu các loss tensor đã detach trên GPU và chỉ chuyển giá trị về CPU khi ghi log hoặc kết thúc epoch.

Số lần lấy loss từ GPU về CPU theo thiết kế giảm từ 625 xuống 8 lần mỗi epoch, tương đương 98.72%. Điều này giúp giảm các điểm đồng bộ không cần thiết trong training loop và cho phép CPU tiếp tục điều phối các tác vụ CUDA.

Loss tail mean giảm nhẹ từ 1.8788 xuống 1.8716. Prediction agreement vẫn đạt 100% và benchmark xác nhận valid = true.

Inference throughput gần như không đổi, phù hợp với phạm vi thay đổi chỉ nằm trong training loop.

Mặc dù p95 latency giảm và cold start tăng, chưa đủ bằng chứng để quy các thay đổi này trực tiếp cho tối ưu loss-sync, vì inference implementation không được sửa và tài nguyên Colab có thể biến động giữa các lượt đo.

### Kết luận

- Thí nghiệm hợp lệ và mang lại cải thiện hiệu năng training đáng kể.
- Giữ lại tối ưu loss-sync trong pipeline.py.
- Sử dụng cấu hình loss-sync làm nền cho thí nghiệm tiếp theo.
- Tiếp tục giữ NUM_WORKERS = 0.

Bài học: Tối ưu GPU pipeline không chỉ là tăng tốc các phép tính trên GPU mà còn cần giảm những điểm đồng bộ không cần thiết giữa CPU và GPU. Việc giảm synchronization overhead có thể cải thiện throughput mà không cần thay đổi model architecture hoặc precision.

## 4. Experiment 03 — FP16 Mixed Precision Training

**Tag:** `amp-fp16`

**Starting configuration:** `loss-sync`

### Bottleneck quan sát được

Baseline profiling ghi nhận move + compute mất 17.2 ms/step. Trong tổng Self CUDA time:

- Convolution backward chiếm 47.27%.
- cuDNN convolution forward chiếm 26.19%.
- Tổng hai nhóm chiếm 73.46%.

Đây là bằng chứng cho thấy convolution là một hướng tối ưu tính toán đáng kiểm chứng.

### Nguyên nhân nghi ngờ

Training pipeline hiện sử dụng FP32. GPU Tesla T4 có Tensor Cores hỗ trợ FP16, nhưng pipeline chưa sử dụng mixed precision để tận dụng khả năng này.

### Thay đổi dự kiến

Áp dụng Automatic Mixed Precision (AMP) cho training bằng:

- torch.autocast với FP16.
- GradScaler để giảm nguy cơ gradient underflow.

Kế thừa tối ưu loss-sync từ Experiment 02.

Giữ nguyên batch size, NUM_WORKERS, model architecture, optimizer và inference implementation.

### Kỳ vọng

- Tăng training throughput so với loss-sync.
- Giảm thời gian hoàn thành một epoch.
- Tận dụng Tensor Cores cho các phép toán phù hợp.
- Duy trì loss guard và prediction agreement ≥ 98%.

### Rủi ro và đánh đổi

FP16 có phạm vi biểu diễn và độ chính xác thấp hơn FP32, có thể gây sai khác số học hoặc gradient underflow.

Mixed precision cũng phát sinh chi phí chuyển đổi kiểu dữ liệu và gradient scaling. Vì vậy, hiệu năng thực tế không nhất thiết tăng.

Kết quả cần được kiểm chứng bằng frozen benchmark.

### Kết quả thực nghiệm

- Tag: `amp-fp16`
- Commit: `b278f15`
- Pipeline SHA: `6c72277480cffcf2`
- Starting configuration: `loss-sync`
- Evidence: `results/s1/bench_amp-fp16.json`

| Metric                       | loss-sync | amp-fp16 |  Thay đổi |
| ---------------------------- | --------: | -------: | --------: |
| Training throughput (img/s)  |    977.49 |   828.68 |   -15.22% |
| Epoch time (s)               |    10.230 |   12.067 |   +17.96% |
| Loss tail mean               |    1.8716 |   1.8274 |    -2.37% |
| Inference throughput (img/s) |   1793.80 |  1794.71 |    +0.05% |
| p50 latency (ms)             |     3.443 |    3.493 |    +1.46% |
| p95 latency (ms)             |     3.891 |    3.928 |    +0.96% |
| Cold start (s)               |    0.2835 |   0.2153 |   -24.06% |
| Prediction agreement         |      100% |     100% | Không đổi |
| Valid                        |      True |     True |      PASS |

### Phân tích kết quả

Training throughput tăng 8.77% so với baseline nhưng giảm 15.22% so với cấu hình loss-sync. Vì thí nghiệm kế thừa loss-sync, cần sử dụng loss-sync làm đối chứng trực tiếp để đánh giá tác động riêng của AMP.

Các nguyên nhân tiềm năng:

- Batch size 16 có thể chưa đủ lớn để khai thác hiệu quả Tensor Cores.
- Autocast phát sinh chi phí chuyển đổi kiểu dữ liệu.
- GradScaler phát sinh chi phí scaling, unscaling và kiểm tra gradient.
- GradScaler có thể tạo thêm synchronization overhead, làm giảm lợi ích của tối ưu loss-sync.

Các nguyên nhân trên là giả thuyết giải thích kết quả, chưa được xác nhận bằng profiling riêng.

Loss tail mean giảm từ 1.8716 xuống 1.8274. Prediction agreement đạt 100% và frozen benchmark xác nhận valid = true.

Inference throughput gần như không đổi, phù hợp với phạm vi thay đổi chỉ nằm trong training loop.

### Kết luận

- Thí nghiệm hợp lệ nhưng không cải thiện hiệu năng so với cấu hình đối chứng loss-sync.
- Không giữ AMP trong cấu hình tối ưu cuối cùng.
- Giữ lại benchmark amp-fp16 và commit tương ứng làm bằng chứng thực nghiệm.
- Khôi phục pipeline về cấu hình loss-sync.
- Chọn loss-sync làm ứng viên tốt nhất dựa trên training throughput đã đo.

**Bài học:** Mixed precision không đảm bảo tăng hiệu năng trong mọi workload. Lợi ích tính toán từ FP16 cần lớn hơn chi phí chuyển đổi kiểu dữ liệu, gradient scaling và synchronization. Mọi tối ưu cần được đánh giá bằng benchmark thực tế thay vì chỉ dựa trên khả năng lý thuyết của phần cứng.
