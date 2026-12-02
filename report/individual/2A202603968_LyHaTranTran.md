# Báo cáo cá nhân — Day18 Track3: Memory Systems for AI Agent

## Thông tin và cách tái hiện

- Họ và tên: Lý Hà Trân Trân
- MSSV: `2A202603968`
- Link repo: https://github.com/TranHa161/K5-L3B-Track3-Day18-LyHaTranTran-2A202603968-MemorySystems4Agent
- Commit code đã chạy: `b17dbc9` trên `main`, gồm bản sửa trích fact trong `lab/src/memory_store.py` và `lab/src/agent_advanced.py`, test cá nhân và log `lab/results/`. Toàn bộ log được sinh từ đúng mã nguồn trong commit này; các commit sau đó (nếu có) chỉ sửa báo cáo.
- Môi trường: Windows 11, Python 3.15.2 (`.venv`), chỉ cài bộ offline (`pip install -r lab/config/requirements.txt`), không dùng API key.
- Lệnh tái hiện (Git Bash, có `pipefail` để không che mã lỗi):
  ```bash
  set -o pipefail
  .venv/Scripts/python.exe lab/tools/check_frozen.py
  .venv/Scripts/python.exe lab/tools/test_lab.py lab/tests/autograder -q 2>&1 | tee lab/results/pytest-core.txt
  .venv/Scripts/python.exe lab/tools/test_lab.py lab/tests/student -q 2>&1 | tee lab/results/pytest-student.txt
  .venv/Scripts/python.exe lab/src/benchmark.py 2>&1 | tee lab/results/benchmark.txt
  ```
  Kết quả: `FROZEN OK: 39/39`, `27 passed` (core), `5 passed` (student), toàn suite `python lab/tools/test_lab.py -q` cho `52 passed`; mọi lệnh exit code 0.

## Thiết kế CP1–CP3

- **Estimator (`estimate_tokens`)**: Loại bỏ khoảng trắng hai đầu, trả `0` nếu rỗng, ngược lại ước lượng `(len(stripped) + 3) // 4`. Dùng chung cho cả hai agent và benchmark.
- **Hồ sơ bền vững (`UserProfileStore`)**: Lưu mỗi user thành một file `<safe_id>.md` dưới `root_dir`. `path_for` chặn ký tự điều hướng (`/`, `\`, `..`, `:`) và kiểm tra `is_relative_to(root_resolved)` để chống path traversal. Hỗ trợ `read_text`, `write_text`, `edit_text` (thay 1 lần xuất hiện) và `file_size`. Định dạng hồ sơ là Markdown `- key: value`, mỗi khóa một giá trị mới nhất.
- **Trích xuất fact & xử lý nhiễu (`extract_profile_updates`)**:
  - Tách câu bằng `split_sentences`; bỏ câu hỏi (`_is_question`: kết thúc `?`, chứa cụm hỏi như "ở đâu", "là gì", hoặc từ "gì" như "mình nuôi con gì.") và câu nhiễu (`_is_noise`: đùa, đi họp/ra họp, công tác, du lịch...).
  - **Tên** chỉ lấy khi gắn ngôi thứ nhất (`mình tên là X`, `tên mình là X`) để tên thú cưng ("bé corgi tên Bơ") không ghi đè tên người dùng.
  - **Nghề** (`_extract_profession`): lấy từ `mình/và (đang/vẫn/giờ) làm X`, `nghề (nghiệp) (hiện tại) (vẫn) là X`, `chuyển sang X` (khi câu nói về việc làm). Bỏ nghề bị phủ định ("không còn làm X"), cắt giá trị tại `chứ`/`nhưng`/`nữa` để không lưu cả nghề cũ, và lấy ứng viên xuất hiện sau cùng trong câu.
  - **Nơi ở** (`_extract_location`): bỏ địa danh sau cụm phủ định/nơi cũ (`không còn ở`, `rời`, `chuyển khỏi`, `từ`, `nhắc`, `trước đó`) và bỏ cả câu dặn "đừng lấy X làm nơi ở".
  - **Style trả lời** (`_extract_response_style`): trong câu nói về trả lời/style, ghép các mô tả như `ngắn gọn`, `chi tiết`, `3 bullet`.
- **Compact memory (`CompactMemoryManager`)**: Tách state theo `thread_id`. Khi tổng token của `summary` + `messages` vượt `threshold_tokens` và số tin nhắn lớn hơn `keep_messages`, phần tin nhắn cũ được nén bằng `summarize_messages`, đồng thời giữ lại các dòng `- [fact] ...` để không mất fact ổn định qua nhiều lần nén.
- **BaselineAgent & AdvancedAgent**: `BaselineAgent` chỉ lưu `SessionState` theo `thread_id` trên RAM, không tạo hồ sơ. `AdvancedAgent` theo thứ tự: trích fact → cập nhật `User.md` → append user → đo prompt (`User.md` + `summary` + recent messages) → sinh response → append assistant → cộng counter.

## Hai bảng benchmark CP4

Log chi tiết lưu tại `lab/results/benchmark.txt`.

### Standard Benchmark (10 conversations, 101 turns, 14 recall questions)

| Agent | Agent tokens only | Prompt tokens processed | Cross-session recall | Response quality | Memory growth (bytes) | Compactions |
|---|---:|---:|---:|---:|---:|---:|
| Baseline | 3102 | 13565 | 0.0000 | 0.57 | 0 | 0 |
| Advanced | 3557 | 21017 | 1.0000 | 5.00 | 258 | 0 |

### Long-Context Stress Benchmark (1 conversation, 16 turns, 3 recall questions)

| Agent | Agent tokens only | Prompt tokens processed | Cross-session recall | Response quality | Memory growth (bytes) | Compactions |
|---|---:|---:|---:|---:|---:|---:|
| Baseline | 2891 | 24328 | 0.0000 | 0.83 | 0 | 0 |
| Advanced | 2788 | 8246 | 1.0000 | 5.00 | 137 | 12 |

- **Công thức `Response quality` (0–5)**: `recall_points(answer, expected) * 4.0` cộng `1.0` nếu câu trả lời có nội dung (hoặc `0.5` nếu là câu trả lời fallback `"chưa có thông tin"`), giới hạn trong `[0.0, 5.0]`. Đây là heuristic đo mức độ chứa từ khóa kỳ vọng ở chế độ offline, không phải đánh giá ngữ nghĩa của LLM thật.
- **Chuẩn hóa recall**: Dùng `unicodedata.normalize("NFC", ...).casefold()` trước khi so khớp chuỗi con (`1.0` nếu đủ tất cả, `0.5` nếu một phần, `0.0` nếu không có hoặc `expected` rỗng).
- **Cô lập suite**: Mỗi suite chạy trong `tempfile.TemporaryDirectory()` riêng nên kết quả lặp lại xác định giữa các lần chạy.
- **Phạm vi phép đo**: `Agent tokens only` và `Prompt tokens processed` cộng trên mọi thread của suite (thread train + từng thread recall), dùng chung `estimate_tokens` cho cả hai agent. `Memory growth` = tổng kích thước `User.md` cuối suite trừ kích thước ban đầu. `Compactions` = tổng số lần nén trên mọi thread.
- **Giao thức**: sau mỗi conversation, mỗi câu recall được hỏi trong một thread mới riêng (`<agent>_<conv>_recall_<i>`); `expected_contains` chỉ dùng để chấm, không đưa vào agent.
- **Đối chiếu hai lần chạy**: đã chạy `benchmark.py` hai lần liên tiếp với state sạch; `diff` giữa hai output là rỗng (trùng khớp từng byte).

## Phân tích và test CP5

- **Recall qua instance mới**: `AdvancedAgent` ghi fact vào `User.md` trên đĩa nên khi khởi tạo instance mới và hỏi ở thread mới vẫn truy xuất được; `BaselineAgent` chỉ giữ state trên RAM theo `thread_id` nên quên hoàn toàn ở thread mới (`0.0000`).
- **Chi phí prompt ở hội thoại ngắn vs dài**: Ở Standard, `AdvancedAgent` tốn nhiều `Prompt tokens processed` hơn (`21017` vs `13565`) vì mỗi lượt đều nạp thêm `User.md` mà các thread đều ngắn nên chưa kích hoạt compact (`0` lần). Ở Stress, thread 16 lượt rất dài: Baseline mang nguyên lịch sử vào mỗi lượt (`24328`), còn `CompactMemoryManager` nén `12` lần giúp Advanced chỉ còn `8246` (giảm khoảng 66%) mà vẫn recall đủ.
- **Memory growth**: Baseline không tạo hồ sơ nên luôn `0`. Ở Standard, cả 10 conversation dùng chung user `dungct` nên chỉ có một `User.md`, cuối suite là `258` bytes. File không phình theo số lượt vì mỗi khóa fact (`name`, `location`, `profession`, `interests`, `favorite_drink`, `favorite_food`, `pet`, `response_style`) chỉ giữ **một giá trị mới nhất** (correction ghi đè chứ không append). Ở Stress, `User.md` của `dungct_stress` chỉ `137` bytes dù thread dài 16 lượt. Memory growth tăng theo số loại fact, không theo độ dài hội thoại. Đổi lại, nếu trích sai thì fact sai cũng ghi đè fact đúng, nên chất lượng trích fact quyết định recall.
- **Lỗi recall đã tìm ra và sửa** (trước khi sửa: recall Advanced `0.6786` / `0.5000`, quality `3.71` / `3.00`). Mình viết script chẩn đoán in từng câu recall trượt kèm câu trả lời, và thấy mọi lỗi đều đến từ regex trích fact chứ không phải do mất hồ sơ:
  - *Tên bị ghi đè bởi tên thú cưng*: "Mình nuôi một bé corgi tên Bơ" sinh `name: Bơ`, nên trượt câu hỏi tên ở conv-05, conv-09, conv-10. Sửa: tên phải gắn ngôi thứ nhất.
  - *Correction nghề lưu cả nghề cũ*: `profession: MLOps engineer chứ không còn là backend engineer nữa nhé`. Đây đúng là kiểu "liệt kê cả cũ lẫn mới" mà đề cảnh báo. Ở conv-06, "không còn làm backend engineer nữa, giờ chuyển sang MLOps engineer" không được ghi nhận. Sửa: bỏ nghề bị phủ định, hỗ trợ `chuyển sang`, cắt tại `chứ`/`nữa`.
  - *Câu hỏi bị coi là fact*: "Nhắc lại giúp mình: tên, món ăn yêu thích và mình nuôi con gì." (kết thúc bằng dấu chấm) sinh `pet: con gì`, làm mất `corgi`. Sửa: câu có từ "gì" được coi là câu hỏi.
  - *Location sai*: "Nếu sau này mình có nhắc lại Đà Nẵng như ví dụ cũ thì đừng lấy nó làm nơi ở hiện tại" ghi đè `Huế`. Sửa: bỏ câu có "đừng" và địa danh sau "nhắc".
  - *Stress*: "compact đang làm đúng việc của nó" sinh `profession: đúng việc của nó`; style chỉ có `ngắn gọn` mà thiếu `3 bullet`. Sửa: nghề phải có chủ ngữ ngôi thứ nhất; style ghép cả mô tả `N bullet`.
  - Câu "mình còn ở Huế không?" không được nhận là câu hỏi nơi ở. Sửa: thêm từ khóa `còn ở`/`đang ở` trong `_offline_response`.
- **Cảnh báo về con số 1.0**: các quy tắc trên được rút ra từ chính dataset benchmark nên có nguy cơ overfit. Để kiểm tra tính tổng quát, mình thêm test ngoài dataset (tên/nghề khác: "Hoài Thu", mèo "Mướp", tester → data engineer). Regex tiếng Việt vẫn dễ sai với cách diễn đạt chưa gặp, ví dụ "giờ mình đã là PM" hay tên viết thường.
- **Giới hạn**: So khớp chuỗi con không kiểm tra được ngữ cảnh phủ định nếu câu trả lời liệt kê cả giá trị cũ; `summary` heuristic có thể mất chi tiết phụ nếu không phải fact được trích xuất; quality 0–5 chỉ là heuristic từ khóa, không đo tính tự nhiên hay đúng ngữ nghĩa; token là ước lượng `len/4`, không phải hóa đơn API.
- **Test cá nhân (`lab/tests/student/test_agents.py`)**, log ở `lab/results/pytest-student.txt`:
  1. `test_user_markdown_read_write_edit`: tạo, đọc, sửa (`edit_text`) và kích thước file `User.md`.
  2. `test_compact_trigger`: thread dài kích hoạt `compaction_count >= 1`.
  3. `test_cross_session_recall`: `AdvancedAgent` nhớ qua instance mới và thread mới, còn `BaselineAgent` thì quên.
  4. `test_compact_reduces_prompt_load_on_long_thread`: `AdvancedAgent` có `prompt_token_usage` thấp hơn `BaselineAgent` trên thread dài.
  5. `test_extraction_edge_cases_outside_dataset` (ca ngoài dataset): tên thú cưng không ghi đè tên, câu "nuôi con gì." không thành fact, correction nghề chỉ giữ nghề mới, kiểm tra end-to-end qua `AdvancedAgent`.
- **Các lỗi khác đã sửa trước đó**:
  - Trong `CompactMemoryManager`, khi nén nhiều lần liên tiếp, fact đầu tiên (`Mình tên là Ngọc An.`) bị đẩy khỏi `summary` nếu chỉ giữ 6 dòng cuối; đã sửa bằng cách giữ riêng các dòng `- [fact] ...`.
  - Câu `"Mình làm backend engineer."` chưa khớp pattern nghề nghiệp; đã bổ sung pattern ngôi thứ nhất + `làm`.

## Bonus và tự đánh giá

- Không thực hiện bonus (B1 confidence threshold, B2 memory decay, B3 live mode). `_maybe_build_langchain_agent` vẫn để `NotImplementedError` vì chỉ phục vụ live mode.
- Bằng chứng chung: `check_frozen.py` đạt `39/39`, toàn bộ `52 passed` (`autograder` 27 + `student` 5 + hạ tầng 20).

| Mã | Tiêu chí | Tối đa | Tự chấm | Ghi chú |
|---|---|---:|---:|---|
| C1 | Estimator | 5 | 5 | 0 cho chuỗi rỗng, dùng chung cho hai agent |
| C2 | CRUD hồ sơ, đường dẫn | 10 | 10 | Chặn path traversal, tách user |
| C3 | Compact | 15 | 14 | Giảm ~66% prompt ở stress; summary heuristic có thể mất chi tiết phụ |
| C4 | Baseline và counter | 10 | 10 | Nhớ cùng thread, quên thread mới, không tạo `User.md` |
| C5 | Persistent recall | 15 | 15 | Nhớ qua instance mới, prompt gồm profile + summary + recent |
| C6 | Correction, nhiễu, tách user | 10 | 9 | Correction nghề/nơi ở, lọc câu hỏi/đùa/đi họp, có test ngoài dataset; regex vẫn có thể sai với cách nói chưa gặp |
| C7 | Định nghĩa chỉ số | 10 | 10 | Recall 0/0.5/1, quality 0–5, đủ 6 cột |
| C8 | Giao thức benchmark | 10 | 10 | Thread recall riêng, state sạch, hai lần chạy trùng khớp |
| C9 | Test cá nhân | 5 | 5 | 4 test cốt lõi + 1 test ngoài dataset, đều có assertion thật |
| C10 | Báo cáo và bằng chứng | 10 | 10 | Đủ mục, log UTF-8 gắn với commit nộp bài |
| | **Bắt buộc** | **100** | **98** | |
| | **Bonus** | **10** | **0** | Không thực hiện |

## AI, tài liệu tham khảo và khó khăn

- **AI hỗ trợ**: Sử dụng trợ lý AI (Claude Code) để gợi ý cấu trúc code, regex trích xuất tiếng Việt, viết script chẩn đoán recall, viết test cá nhân và tổng hợp báo cáo. Toàn bộ code và kết quả đều được kiểm chứng bằng `pytest` và `benchmark.py` trên máy.
- **Tài liệu tham khảo**: `docs/RULES.md`, `docs/CHECKPOINTS.md`, `docs/contracts.md`, `docs/SUBMISSION.md`.
- **Khó khăn**:
  - Trích fact tiếng Việt bằng regex rất dễ khớp nhầm (tên thú cưng, cụm "làm đúng việc của nó", câu hỏi có "con gì"). Pass toàn bộ test cố định vẫn chưa bảo đảm recall cao trên dataset; phải đọc từng câu trả lời mới thấy lỗi. Khi sửa cũng phải cân nhắc để không overfit vào dataset.
  - Giữ fact qua nhiều lần compact: ban đầu summary chỉ giữ vài dòng cuối nên mất fact cũ; đã tách riêng các dòng `[fact]`.
  - Log trên Windows: `Tee-Object` của PowerShell 5.1 ghi UTF-16 khiến log khó đọc trên GitHub; đã chạy lại bằng Git Bash với `tee` + `pipefail` để log là UTF-8 và giữ đúng exit code.
