import { ChangeDetectionStrategy, Component, inject, input, OnDestroy, signal } from '@angular/core';
import { DatePipe } from '@angular/common';
import { RouterModule } from '@angular/router';
import { Subscription } from 'rxjs';
import { ConversationsService } from '@app/services/conversations.service';
import { ConversationSummary, SseConversationCreatedEvent, SseTitleGeneratedEvent } from '@app/services/model/assistant-api.model';
import { ApplicationEventRegistry } from '@app/services/application-event-registry.service';

@Component({
  selector: 'app-conversations-list',
  imports: [RouterModule, DatePipe],
  templateUrl: './conversations-list-component.html',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class ConversationsListComponent implements OnDestroy {
  private conversationsService = inject(ConversationsService);
  private appEvents = inject(ApplicationEventRegistry);
  private readonly PAGE_SIZE = 10;
  private currentOffset = 0;
  private subscriptions: Subscription[] = [];

  newConversationLink = input('/app');
  assistantBasePath = input('/app');

  conversations = signal<ConversationSummary[]>([]);
  isLoading = signal(true);
  hasError = signal(false);
  hasMore = signal(false);
  isLoadingMore = signal(false);
  isRetrying = signal(false);

  constructor() {
    this.subscriptions.push(
      this.conversationsService.listConversations(this.PAGE_SIZE, 0).subscribe({
        next: (response) => {
          this.conversations.set(response.data);
          this.hasMore.set(response.pagination.hasMore);
          this.currentOffset = response.data.length;
          this.isLoading.set(false);
        },
        error: () => {
          this.hasError.set(true);
          this.isLoading.set(false);
        },
      })
    );

    this.subscriptions.push(
      this.appEvents.on<SseConversationCreatedEvent['content']>('conversation_created').subscribe((content) => {
        const newConversation: ConversationSummary = {
          session_id: content.conversation_id,
          session_title: content.title ?? '',
          agent_id: '',
          user_email: '',
          created_at: content.created_at,
          updated_at: content.created_at,
        };
        this.conversations.update((current) => [newConversation, ...current]);
        this.currentOffset += 1;
      })
    );

    this.subscriptions.push(
      this.appEvents.on<SseTitleGeneratedEvent['content']>('title_generated').subscribe((content) => {
        this.conversations.update((current) =>
          current.map((c) =>
            c.session_id === content.conversation_id
              ? { ...c, session_title: content.title }
              : c
          )
        );
      })
    );
  }

  retry(): void {
    if (this.isRetrying()) return;
    this.isRetrying.set(true);
    this.hasError.set(false);

    this.subscriptions.push(
      this.conversationsService.listConversations(this.PAGE_SIZE, 0).subscribe({
        next: (response) => {
          this.conversations.set(response.data);
          this.hasMore.set(response.pagination.hasMore);
          this.currentOffset = response.data.length;
          this.isRetrying.set(false);
        },
        error: () => {
          this.hasError.set(true);
          this.isRetrying.set(false);
        },
      })
    );
  }

  loadMore(): void {
    if (this.isLoadingMore()) return;
    this.isLoadingMore.set(true);

    this.subscriptions.push(
      this.conversationsService.listConversations(this.PAGE_SIZE, this.currentOffset)
        .subscribe({
          next: (response) => {
            this.conversations.update(current => [...current, ...response.data]);
            this.hasMore.set(response.pagination.hasMore);
            this.currentOffset += response.data.length;
            this.isLoadingMore.set(false);
          },
          error: () => {
            this.isLoadingMore.set(false);
          },
        })
    );
  }

  ngOnDestroy(): void {
    this.subscriptions.forEach(sub => sub.unsubscribe());
  }
}
