import {
  Component,
  ChangeDetectionStrategy,
  inject,
  signal,
  OnDestroy,
} from '@angular/core';
import { ActivatedRoute, Router } from '@angular/router';
import { Subscription } from 'rxjs';
import { ConversationsService } from '@app/services/conversations.service';
import { ApplicationEventRegistry } from '@app/services/application-event-registry.service';
import {
  MessageSummary,
  SseEvent,
  SseConversationCreatedEvent,
  SseTitleGeneratedEvent,
  SseToolResultEvent,
} from '@app/services/model/assistant-api.model';
import { ChatMessagesComponent, ChatMessage, enrichMessages } from '@app/components/common/chat-messages-component/chat-messages-component';
import { WidgetRegistry } from '@app/components/widget-core';

@Component({
  selector: 'app-new-conversation-component',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [ChatMessagesComponent],
  templateUrl: './new-conversation-component.html',
})
export class NewConversationComponent implements OnDestroy {
  private conversationsService = inject(ConversationsService);
  private route = inject(ActivatedRoute);
  private appEvents = inject(ApplicationEventRegistry);
  private router = inject(Router);
  private widgetRegistry = inject(WidgetRegistry);

  protected messages = signal<ChatMessage[]>([]);
  protected streamingText = signal<string | null>(null);
  protected isStreaming = signal(false);
  protected errorMessage = signal<string | null>(null);

  private streamSub?: Subscription;
  private createdConversationId: string | null = null;

  ngOnDestroy(): void {
    this.streamSub?.unsubscribe();
  }

  onMessageSent(text: string): void {
    if (this.isStreaming()) return;

    const userMsg: MessageSummary = {
      message_id: crypto.randomUUID(),
      session_id: '',
      role: 'user',
      content: text,
      created_at: new Date().toISOString(),
    };
    this.messages.update((msgs) => [...msgs, ...enrichMessages([userMsg])]);

    this.isStreaming.set(true);
    this.streamingText.set('');
    this.errorMessage.set(null);
    this.createdConversationId = null;

    this.streamSub = this.conversationsService
      .createConversation({ type: 'text', text })
      .subscribe({
        next: (event: SseEvent) => {
          if (event.type === 'conversation_created') {
            const created = event as SseConversationCreatedEvent;
            this.createdConversationId = created.content.conversation_id;
            this.appEvents.emit('conversation_created', created.content);
          } else if (event.type === 'title_generated') {
            const titleEvent = event as SseTitleGeneratedEvent;
            this.appEvents.emit('title_generated', titleEvent.content);
          } else if (event.type === 'text') {
            this.streamingText.update((prev) => (prev ?? '') + event.content.text);
          } else if (event.type === 'tool_result') {
            this.handleToolResult(event);
          } else if (event.type === 'error') {
            this.errorMessage.set(event.content.message);
          }
        },
        error: () => {
          this.errorMessage.set('Error al crear la conversación. Inténtalo de nuevo.');
          this.isStreaming.set(false);
          this.streamingText.set(null);
        },
        complete: () => {
          this.isStreaming.set(false);
          this.streamingText.set(null);

          if (this.createdConversationId) {
            const assistantId = this.route.parent?.snapshot.paramMap.get('assistantId') ?? '';
            this.router.navigate(['/app', assistantId, this.createdConversationId]);
          }
        },
      });
  }

  private handleToolResult(event: SseToolResultEvent): void {
    const { result, result_widget } = event.content;
    if (!result_widget || !this.widgetRegistry.has(result_widget)) return;

    const widgetMsg: ChatMessage = {
      message_id: crypto.randomUUID(),
      session_id: '',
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
