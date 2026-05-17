"""Echo workflow — smoke test del framework.

NO usa LLM ni MAF Workflow. Es un async generator simple que emite eventos
SSE compatibles con el formato definido en `framework/api/schemas.py`.
Sirve como validación end-to-end del plumbing: WorkflowProvider lo carga,
workflows_router lo expone via SSE, frontend lo consume.

El feature `analisis-pdf-bcp-visa` reemplazará este patrón con un
`WorkflowBuilder` real de `agent-framework==1.2.2`.
"""
