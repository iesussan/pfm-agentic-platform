import {
  Component,
  inject,
  signal,
  ChangeDetectionStrategy,
  OnInit,
  OnDestroy,
  viewChild,
} from '@angular/core';
import { ActivatedRoute } from '@angular/router';
import { Subscription } from 'rxjs';
import { ConversationsService } from '@app/services/conversations.service';
import {
  MessageSummary,
  PaginationMeta,
  SseEvent,
  SseToolResultEvent,
} from '@app/services/model/assistant-api.model';
import { AppErrorCard } from '@app/components/common/app-error-card-component/app-error-card-component';
import { ChatMessagesComponent, ChatMessage, enrichMessages } from '@app/components/common/chat-messages-component/chat-messages-component';
import { WidgetRegistry } from '@app/components/widget-core';

@Component({
  selector: 'app-conversation-chat-component',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [AppErrorCard, ChatMessagesComponent],
  templateUrl: './conversation-chat-component.html',
  host: { class: 'block h-full' },
})
export class ConversationChatComponent implements OnInit, OnDestroy {
  private route = inject(ActivatedRoute);
  private conversationsService = inject(ConversationsService);
  private widgetRegistry = inject(WidgetRegistry);

  private conversationId = signal<string | null>(null);
  protected messages = signal<ChatMessage[]>([]);
  protected streamingText = signal<string | null>(null);
  protected isStreaming = signal(false);
  protected isLoading = signal(false);
  protected loadError = signal<string | null>(null);
  protected errorMessage = signal<string | null>(null);

  private pagination = signal<PaginationMeta | null>(null);
  private readonly pageSize = 10;

  private chatMessages = viewChild<ChatMessagesComponent>('chatMessages');

  private streamSub?: Subscription;
  private routeSub?: Subscription;

  ngOnInit(): void {
    this.routeSub = this.route.paramMap.subscribe(params => {
      const id = params.get('conversationId');
      this.conversationId.set(id);
      if (id) {
        this.loadMessages(id);
      }
    });
  }

  ngOnDestroy(): void {
    this.streamSub?.unsubscribe();
    this.routeSub?.unsubscribe();
  }

  private loadMessages(id: string): void {
    this.isLoading.set(true);
    this.loadError.set(null);
    this.conversationsService.listMessages(id, this.pageSize).subscribe({
      next: (res) => {
        this.messages.set(enrichMessages(res.data));
        this.pagination.set(res.pagination);
        this.isLoading.set(false);
        // Initialize pagination in chat-messages after render
        requestAnimationFrame(() => {
          this.chatMessages()?.initPagination(res.pagination);
        });
      },
      error: () => {
        this.loadError.set('No se pudieron cargar los mensajes de esta conversación.');
        this.isLoading.set(false);
      },
    });
  }

  loadOlderMessages(): void {
    const id = this.conversationId();
    const pag = this.pagination();
    if (!id || !pag) return;

    const newOffset = pag.offset + pag.limit;
    if (newOffset >= pag.total) return;

    this.conversationsService.listMessages(id, this.pageSize, newOffset).subscribe({
      next: (res) => {
        // Prepend older messages to the beginning
        this.messages.update(current => [...enrichMessages(res.data), ...current]);
        this.pagination.set(res.pagination);
        this.chatMessages()?.prependMessages(res.data, res.pagination);
      },
      error: () => {
        this.chatMessages()?.prependMessages([], pag);
      },
    });
  }

  retryLoad(): void {
    const id = this.conversationId();
    if (id) {
      this.loadMessages(id);
    }
  }

  onMessageSent(text: string): void {
    const id = this.conversationId();
    if (!id || this.isStreaming()) return;

    const userMsg: MessageSummary = {
      message_id: crypto.randomUUID(),
      session_id: id,
      role: 'user',
      content: text,
      created_at: new Date().toISOString(),
    };
    this.messages.update((msgs) => [...msgs, ...enrichMessages([userMsg])]);
    this.isStreaming.set(true);
    this.streamingText.set('');
    this.errorMessage.set(null);

    const payload = [{ type: 'text' as const, text }];
    this.streamSub = this.conversationsService.sendMessage(id, payload).subscribe({
      next: (event: SseEvent) => {
        if (event.type === 'text') {
          this.streamingText.update((prev) => (prev ?? '') + event.content.text);
        } else if (event.type === 'tool_result') {
          this.handleToolResult(event);
        } else if (event.type === 'error') {
          this.errorMessage.set(event.content.message);
        }
      },
      error: () => {
        this.errorMessage.set('Error al enviar el mensaje. Inténtalo de nuevo.');
        this.isStreaming.set(false);
        this.streamingText.set(null);
      },
      complete: () => {
        const finalText = this.streamingText();
        if (finalText) {
          const assistantMsg: MessageSummary = {
            message_id: crypto.randomUUID(),
            session_id: id,
            role: 'assistant',
            content: finalText,
            created_at: new Date().toISOString(),
          };
          this.messages.update((msgs) => [...msgs, ...enrichMessages([assistantMsg])]);
        }
        this.streamingText.set(null);
        this.isStreaming.set(false);
      },
    });
  }

  private handleToolResult(event: SseToolResultEvent): void {
    const { result, result_widget } = event.content;
    if (!result_widget || !this.widgetRegistry.has(result_widget)) return;

    const widgetMsg: ChatMessage = {
      message_id: crypto.randomUUID(),
      session_id: this.conversationId() ?? '',
      role: 'tool',
      content: '',
      created_at: new Date().toISOString(),
      bucketId: '',
      isToday: true,
      widgets: [{ toolType: result_widget, resultJson: result }],
    };
    this.messages.update((msgs) => [...msgs, widgetMsg]);
  }
}
