import {
  Component,
  ChangeDetectionStrategy,
  ChangeDetectorRef,
  input,
  output,
  inject,
  AfterViewChecked,
  ElementRef,
  viewChild,
  signal,
  computed,
} from '@angular/core';
import { DatePipe } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { MarkdownComponent } from 'ngx-markdown';
import { MessageSummary, PaginationMeta } from '@app/services/model/assistant-api.model';
import { WidgetOutletComponent } from '@app/components/widget-core';
import type { WidgetAction } from '@app/components/widget-core';

export interface ChatPaginationState {
  total: number;
  loaded: number;
}

export interface WidgetPayload {
  toolType: string;
  resultJson: string;
}

export interface ChatMessage extends MessageSummary {
  bucketId: string;   // ISO date e.g. '2026-04-06'
  isToday: boolean;
  widgets: WidgetPayload[];
}

export function enrichMessages(messages: MessageSummary[]): ChatMessage[] {
  const todayBucket = toISODate(new Date());
  return messages.map(msg => {
    const bucketId = toISODate(new Date(msg.created_at));
    const widgets = extractWidgets(msg);
    return { ...msg, bucketId, isToday: bucketId === todayBucket, widgets };
  });
}

function extractWidgets(msg: MessageSummary): WidgetPayload[] {
  if (!msg.events?.length) return [];
  const widgets: WidgetPayload[] = [];
  for (const event of msg.events) {
    if (event.type === 'tool_result') {
      const c = event.content as { result_widget?: string; result?: string };
      if (c.result_widget && c.result) {
        widgets.push({ toolType: c.result_widget, resultJson: c.result });
      }
    }
  }
  return widgets;
}

function toISODate(date: Date): string {
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`;
}

function formatBucketLabel(bucketId: string): string {
  const [y, m, d] = bucketId.split('-').map(Number);
  const date = new Date(y, m - 1, d);
  const now = new Date();
  const todayBucket = toISODate(now);
  const yesterdayBucket = toISODate(new Date(now.getFullYear(), now.getMonth(), now.getDate() - 1));

  if (bucketId === todayBucket) return $localize`:@@chat-date-today:Hoy`;
  if (bucketId === yesterdayBucket) return $localize`:@@chat-date-yesterday:Ayer`;
  return date.toLocaleDateString(undefined, { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' });
}

@Component({
  selector: 'app-chat-messages',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [FormsModule, MarkdownComponent, DatePipe, WidgetOutletComponent],
  templateUrl: './chat-messages-component.html',
  host: { class: 'flex flex-col h-full' },
})
export class ChatMessagesComponent implements AfterViewChecked {
  private cdr = inject(ChangeDetectorRef);

  messages = input<ChatMessage[]>([]);
  streamingText = input<string | null>(null);
  isStreaming = input(false);
  errorMessage = input<string | null>(null);
  inputPlaceholder = input('Escribe un mensaje... (Enter para enviar)');
  hideEmptyState = input(false);

  messageSent = output<string>();
  loadMore = output<void>();

  protected onWidgetAction(action: WidgetAction): void {
    if (action.actionId === 'assistantMessage') {
      const { message } = action.payload as { message: string };
      if (message) {
        this.messageSent.emit(message);
      }
    }
  }

  /** Maps message_id of the first message in each date bucket to the bucket label */
  protected bucketChips = computed<Map<string, string>>(() => {
    const msgs = this.messages();
    const chips = new Map<string, string>();
    const seenBuckets = new Set<string>();
    for (const msg of msgs) {
      if (!seenBuckets.has(msg.bucketId)) {
        seenBuckets.add(msg.bucketId);
        chips.set(msg.message_id, formatBucketLabel(msg.bucketId));
      }
    }
    return chips;
  });

  protected inputText = '';
  private isInitialLoad = true;
  private shouldScrollToBottom = false;
  private userNearBottom = true;
  private prevMessageCount = 0;
  private prevStreamingText: string | null = null;

  private paginationState = signal<ChatPaginationState>({ total: 0, loaded: 0 });
  protected isLoadingOlder = signal(false);
  hasMoreMessages = computed(() => this.paginationState().loaded < this.paginationState().total);

  private messagesContainer = viewChild<ElementRef<HTMLElement>>('messagesContainer');
  private messagesEnd = viewChild<ElementRef<HTMLElement>>('messagesEnd');
  private textareaRef = viewChild<ElementRef<HTMLTextAreaElement>>('textarea');

  ngAfterViewChecked(): void {
    const currentCount = this.messages().length;
    const currentStreaming = this.streamingText();

    if (currentCount !== this.prevMessageCount || currentStreaming !== this.prevStreamingText) {
      // Scroll to bottom on initial load, or on new messages/streaming only if user is near bottom
      if (this.isInitialLoad) {
        this.shouldScrollToBottom = true;
      } else if (!this.isLoadingOlder()) {
        if (currentStreaming !== this.prevStreamingText && this.userNearBottom) {
          this.shouldScrollToBottom = true;
        } else if (currentCount > this.prevMessageCount && this.userNearBottom) {
          this.shouldScrollToBottom = true;
        }
      }
      this.prevMessageCount = currentCount;
      this.prevStreamingText = currentStreaming;
    }

    if (this.shouldScrollToBottom) {
      this.shouldScrollToBottom = false;
      const container = this.messagesContainer()?.nativeElement;
      if (!container) return;

      if (this.isInitialLoad) {
        // Wait for markdown/content to render before scrolling
        setTimeout(() => {
          container.scrollTop = container.scrollHeight;
          if (currentCount > 0) {
            this.isInitialLoad = false;
          }
        });
      } else {
        requestAnimationFrame(() => {
          container.scrollTop = container.scrollHeight;
        });
      }
    }
  }

  onMessagesScroll(event: Event): void {
    const el = event.target as HTMLElement;
    const threshold = 50;

    // Track whether the user is near the bottom of the scroll container
    this.userNearBottom = el.scrollHeight - el.scrollTop - el.clientHeight < threshold;

    // Load older messages when scrolled to the top
    if (el.scrollTop <= 0 && this.hasMoreMessages() && !this.isLoadingOlder()) {
      this.isLoadingOlder.set(true);
      this.loadMore.emit();
    }
  }

  /**
   * Called by the parent after prepending older messages.
   * Updates pagination state and restores scroll position.
   */
  prependMessages(olderMessages: MessageSummary[], pagination: PaginationMeta): void {
    const container = this.messagesContainer()?.nativeElement;
    const prevScrollHeight = container?.scrollHeight ?? 0;

    this.paginationState.update(s => ({
      total: pagination.total,
      loaded: s.loaded + olderMessages.length,
    }));

    // Restore scroll position after Angular renders the new messages
    requestAnimationFrame(() => {
      if (container) {
        container.scrollTop = container.scrollHeight - prevScrollHeight;
      }
      this.isLoadingOlder.set(false);
    });
  }

  /**
   * Called by the parent after the initial load to set pagination state.
   */
  initPagination(pagination: PaginationMeta): void {
    this.paginationState.set({
      total: pagination.total,
      loaded: pagination.offset + pagination.limit > pagination.total
        ? pagination.total
        : pagination.offset + pagination.limit,
    });
  }

  sendMessage(): void {
    const text = this.inputText.trim();
    if (!text || this.isStreaming()) return;
    this.messageSent.emit(text);
    this.inputText = '';
    this.resetTextareaHeight();
  }

  autoResizeTextarea(): void {
    const textarea = this.textareaRef()?.nativeElement;
    if (!textarea) return;
    textarea.style.height = 'auto';
    textarea.style.height = `${textarea.scrollHeight}px`;
  }

  private resetTextareaHeight(): void {
    const textarea = this.textareaRef()?.nativeElement;
    if (!textarea) return;
    textarea.style.height = 'auto';
  }

  handleKeydown(event: KeyboardEvent): void {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault();
      this.sendMessage();
    }
  }

  setInputText(text: string): void {
    this.inputText = text;
    const textarea = this.textareaRef()?.nativeElement;
    if (textarea) {
      textarea.value = text;
      textarea.style.height = 'auto';
      textarea.style.height = `${textarea.scrollHeight}px`;
    }
    this.cdr.markForCheck();
  }
}
