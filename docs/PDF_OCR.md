# 本机 PDF 读取和识别

## 先看文件本身

PDF 有文字层时，LearnNote 用 [pypdf 7.4.2](https://github.com/py-pdf/pypdf/releases/tag/7.4.2) 读取文字和页码。扫描件会保留原文件，在你点击识别后才用 PDFium 渲染缺少文字的页面，再交给本机 RapidOCR。识别结果是待核对的文字，点击来源可以查看原 PDF。扫描仪拍得不清楚时，要回到原页确认数字和公式。

每批最多识别 24 页。继续时跳过已完成的页，保留旧批次的页码、文字、批注和引用编号。失败页面仍可重试。文字提取和渲染不需要账号、网络或远程模型。

Windows 正式包自带本机识别组件。源码用户可在运行 LearnNote 的同一个 Python 3.12 虚拟环境中安装可选依赖，完成后重启本机服务。

```sh
python -m pip install -r backend/requirements.ocr.txt
```

## 进程与兼容性

- 原生 PDFium 不支持从多个线程并发调用。[上游 API 说明](https://pypdfium2.readthedocs.io/en/stable/python_api.html)
- 一次请求的页面由同一个受控工作进程顺序渲染。进程内的位图、页面和文档都会显式关闭。应用通过临时目录取回有尺寸上限的 RGB 像素，退出请求后清理目录。PDFium 不在常驻服务进程中加载。
- 保留 PDF 大小 32 MiB、总页数 500、单批 24 页、长边 2,400 像素的上限。文字提取和渲染共用最多两个工作进程。每个工作进程有 1 GiB 内存上限和 30 秒运行时限。这个时限不包含识别模型的推理时间。
- 文件损坏、工作进程崩溃或超时不会把失败页面写成已识别。用户可以在原资料上继续重试。
- 已有 PDF 原件、证据编号、识别缓存格式和导出格式保持不变。新环境不依赖 PyMuPDF。

## 发行检查

Python 绑定固定使用 [pypdfium2 5.16.0](https://pypi.org/project/pypdfium2/5.16.0/)，本次检查的官方 wheel 均含 PDFium 161.0.8216.0。Windows x64、Linux glibc x64 和 arm64、macOS 13 或更高版本的 x64 和 arm64，五个 wheel 中的 37 份许可文本逐份比对一致。仓库仅规范了行尾空白和换行。包的声明和依赖许可证分别在[第三方说明](../THIRD_PARTY_NOTICES.md)与[随包文件](../third_party/licenses/pypdfium2/)。

在安装测试和 OCR 依赖的环境中运行以下检查。正式包测试直接调用冻结程序，检查文本解析、坏文件拒绝和 RGB 页面渲染。macOS 将命令中的可执行文件路径换为 `dist/LearnNote.app/Contents/MacOS/LearnNote`。

```sh
python -m pip install -r backend/requirements.test.txt -r backend/requirements.ocr.txt
python -c "import pypdfium2, pypdfium2_raw"
python -m unittest backend.tests.test_pdf_security backend.tests.test_pdf_raster backend.tests.test_pdf_ocr_recovery
python scripts/test-installed-pdf.py --executable dist/LearnNote/LearnNote.exe
```

运行源码测试时，先将 `PYTHONPATH` 指向仓库的 `backend` 目录。Linux 的 CI 检查使用真实 OCR 组件，macOS 的原生检查另外运行冻结程序。核对 wheel 的许可证不能代替在目标平台运行这些测试。
