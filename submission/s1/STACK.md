# S1 — GPU Software Stack

## 1. Environment

Môi trường thực nghiệm: Google Colab.

| Component          | Version / Specification                        |
| ------------------ | ---------------------------------------------- |
| Operating System   | Linux                                          |
| Python             | 3.13.16                                        |
| PyTorch            | 2.14.1+cu130                                   |
| CUDA Runtime       | 13.0                                           |
| cuDNN              | 9.28.0                                         |
| NVIDIA Driver      | 580.82.07                                      |
| GPU                | NVIDIA Tesla T4                                |
| GPU Architecture   | Turing                                         |
| Compute Capability | 7.5 (sm_75)                                    |
| GPU Memory         | Khoảng 15 GiB khả dụng theo báo cáo môi trường |
| CPU                | 2 vCPU                                         |
| Model              | ResNet18                                       |

Evidence: `results/env.json`.

## 2. GPU Software Stack

```text
Application (Training / Inference)
                |
                v
         PyTorch Framework
                |
                v
    CUDA Runtime / cuDNN / cuBLAS
                |
                v
          NVIDIA Driver
                |
                v
         Tesla T4 Hardware
```

### 2.1. Application

Application chứa logic nghiệp vụ của workload, bao gồm chuẩn bị dữ liệu, training model ResNet18 và batch inference.

Application sử dụng API của PyTorch thay vì trực tiếp điều khiển GPU.

### 2.2. PyTorch Framework

PyTorch cung cấp Tensor API, automatic differentiation, neural network layers, optimizers và cơ chế thực thi trên CPU hoặc GPU.

Khi tensor và model được đưa lên CUDA device, PyTorch điều phối các phép toán thông qua CUDA kernels và các thư viện GPU phù hợp.

### 2.3. CUDA Runtime and Libraries

- **CUDA Runtime:** Cung cấp API quản lý bộ nhớ GPU, kernel execution, streams và synchronization.
- **cuDNN:** Cung cấp các phép toán được tối ưu cho deep learning, chẳng hạn convolution.
- **cuBLAS:** Cung cấp các phép toán đại số tuyến tính được tối ưu trên GPU.

PyTorch wheel có CUDA support cung cấp hoặc khai báo các dependency CUDA cần thiết. Vì vậy, chạy PyTorch không nhất thiết yêu cầu cài đặt đầy đủ CUDA Toolkit trên host.

### 2.4. NVIDIA Driver

Driver là tầng phần mềm kết nối CUDA application với GPU hardware.

Driver chịu trách nhiệm hỗ trợ quản lý thiết bị, bộ nhớ, thực thi GPU kernels và giao tiếp với GPU.

CUDA Runtime và NVIDIA Driver phải tương thích để application có thể sử dụng GPU.

### 2.5. GPU Hardware

Tesla T4 sử dụng kiến trúc Turing, có compute capability 7.5.

GPU thực thi các phép toán song song thông qua nhiều processing units. Tensor Cores hỗ trợ tăng tốc các phép toán phù hợp với mixed precision.

Tuy nhiên, khả năng tăng tốc của phần cứng không đảm bảo mọi workload đều chạy nhanh hơn. Experiment amp-fp16 trong bài lab cho thấy training throughput giảm 15.22% so với loss-sync.

## 3. Compatibility Questions

### Question 1 — What happens if the PyTorch wheel requires a newer CUDA version than the installed NVIDIA driver supports?

Nếu CUDA Runtime mà PyTorch yêu cầu không tương thích với NVIDIA Driver, quá trình khởi tạo CUDA hoặc thực thi GPU kernels có thể thất bại.

Một thông báo lỗi có thể gặp:

```text
CUDA driver version is insufficient for CUDA runtime version
```

Nguyên nhân là driver không cung cấp đầy đủ khả năng mà CUDA application yêu cầu.

Tuy nhiên, CUDA minor version compatibility cho phép một số application sử dụng runtime mới hơn driver trong cùng họ phiên bản CUDA chính, với những giới hạn nhất định. Vì vậy, không phải mọi khác biệt về phiên bản đều gây lỗi.

Cách xử lý:

- Kiểm tra phiên bản driver bằng `nvidia-smi`.
- Kiểm tra CUDA version của PyTorch bằng `torch.version.cuda`.
- Đối chiếu bảng tương thích chính thức của NVIDIA.
- Nâng cấp driver hoặc sử dụng PyTorch wheel có CUDA version tương thích.

Trong môi trường thực nghiệm, PyTorch 2.14.1+cu130 và NVIDIA Driver 580.82.07 đã chạy thành công các benchmark CUDA trên Tesla T4.

### Question 2 — What happens if a CUDA image contains only sm_90 kernels but runs on a Tesla T4 (sm_75)?

Tesla T4 có compute capability 7.5 (sm_75), trong khi sm_90 tương ứng với kiến trúc Hopper.

Nếu image chỉ chứa GPU kernels được biên dịch cho sm_90 và không có binary hoặc PTX tương thích với sm_75, Tesla T4 không thể thực thi các kernels đó.

Một thông báo lỗi có thể gặp:

```text
CUDA error: no kernel image is available for execution on the device
```

PTX dành cho compute_90 cũng không thể được dùng để biên dịch ngược xuống GPU compute capability 7.5.

Cách xử lý:

- Sử dụng CUDA image có hỗ trợ sm_75.
- Sử dụng PyTorch wheel và GPU libraries hỗ trợ kiến trúc Turing.
- Biên dịch lại custom CUDA kernels với target sm_75.
- Hoặc sử dụng GPU có kiến trúc tương thích với image.

Chỉ nâng cấp NVIDIA Driver không giải quyết được sự không tương thích về kiến trúc phần cứng này.

## 4. Conclusion

Để một GPU workload hoạt động chính xác, cần đảm bảo hai loại tương thích độc lập:

1. Software compatibility: CUDA Runtime và NVIDIA Driver.
2. Hardware compatibility: GPU kernels và GPU Compute Capability.

Môi trường Google Colab trong bài lab đã được xác minh bằng việc thực thi thành công baseline và ba optimization experiments, tất cả đều đạt valid = true.

## 5. References

- NVIDIA CUDA Compatibility: https://docs.nvidia.com/deploy/cuda-compatibility/latest/
- NVIDIA Turing Compatibility Guide: https://docs.nvidia.com/cuda/turing-compatibility-guide/
- NVIDIA CUDA Programming Guide: https://docs.nvidia.com/cuda/cuda-programming-guide/01-introduction/cuda-platform.html
