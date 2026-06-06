```markdown
# Technical Summary of the mcp_servers Module

## PURPOSE
The `mcp_servers` module implements a collection of servers that provide various functionalities around sending and managing emails, generating images using AI, managing memory content for an application, and handling RAG (Retrieval-Augmented Generation) document management. Each server exposes specific APIs that allow for operations related to their respective functionalities.

## KEY FILES
- **`mcp_servers/__init__.py`**: This is an empty initialization file that indicates that the `mcp_servers` directory is a Python package.
- **`mcp_servers/_common.py`**: Contains shared constants and utility functions intended for all MCP servers, including text truncation.
- **`mcp_servers/email_server.py`**: Implements the email handling server, managing functionalities like reading emails, responding, and listing unread emails.
- **`mcp_servers/image_gen_server.py`**: Provides image generation capabilities via OpenAI-compatible APIs, allowing users to generate images based on prompts.
- **`mcp_servers/memory_server.py`**: Exposes memory management functions allowing users to list, add, edit, delete, and search memories.
- **`mcp_servers/rag_server.py`**: Manages Retrieval-Augmented Generation (RAG) documents, including adding and removing document directories and listing indexed documents.

## DEPENDENCIES
- **Internal Dependencies**:
  - `mcp.server`: Base server functionality.
  - `mcp.types`: Custom data types.
  - `src` package: Contains core functionality shared among the various servers, such as access to settings, memory management, and RAG management.
  
- **External Dependencies**:
  - `sqlite3`: For database interactions in `email_server.py`.
  - `html`, `email`, `asyncio`, `smtplib`, etc.: Standard libraries used across various files for functionalities like managing email, asynchronous programming, and data formatting.

## PATTERNS ENFORCED
- All servers inherit from a common `Server` class, ensuring a uniform interface for operations across servers.
- Asynchronous programming patterns are heavily utilized, particularly with the use of `async`/`await`, promoting non-blocking I/O operations.
- Efficient configurations are handled through environment variables and database storing, enabling fallback mechanisms for each server.

## HARD CONSTRAINTS
- The server structure and methods cannot be altered significanty without affecting the main functionalities. Each server follows a defined API and expected behavior that binds the server's logic to external calls, and changing this would cause integration failures.
- The errors and exceptions handling patterns are standardized; altering these may impact the usability of the system.

## INTEGRATION POINTS
- Other modules can interact with `mcp_servers` through the `Server` interface, enabling them to call various tools exposed by these servers. Each server registers tool definitions that can be looked up and called dynamically.
- Each server relies on a calling pattern where specific tools are identified by names, such as `manage_memory` for memory operations and `generate_image` for image generation.

## WHAT'S EASY TO ADD
- New server types that adhere to the `Server` class interface can be added without disrupting existing functionality, as long as they follow the methodology for tool registration and asynchronous calls.
- Additional helper functions in `_common.py`, such as new text manipulations or logging utilities, could easily be integrated.

## WHAT'S RISKY TO TOUCH
- The functions related to database interactions in `email_server.py` (like `_list_accounts_raw`) carry risks due to potential changes in the underlying database schema or structure, which might propagate errors throughout the server's operations.
- The initialization sequences in `memory_server.py` and `rag_server.py` involve complex lazy-loading mechanisms, which require thorough testing if changes are made.

## COMMON FAILURE MODES
- **Email Timeout Errors**: The `EMAIL_SOCKET_TIMEOUT` could cause issues if email servers are slow or unresponsive, leading to operational delays or timeout exceptions.
- **Database Connection Issues**: Failure to connect to the SQLite database could lead to silent failures where no accounts can be retrieved, impacting email functionalities.
- **Asynchronous Bugs**: If not properly handled, the complexities of `asyncio` can introduce race conditions, particularly when initializing shared resources.
- **Improperly Structured Input**: Many server functions expect specific structures for input arguments; deviations can lead to unhandled exceptions or undesired behavior without informative error messages.

---
```