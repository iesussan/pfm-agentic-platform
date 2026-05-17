import { Injectable, inject } from '@angular/core';
import { HttpClient, HttpParams } from '@angular/common/http';
import { Observable } from 'rxjs';
import { switchMap } from 'rxjs/operators';
import { environment } from '../../environments/environment';
import { AuthService } from './auth.service';
import {
  CreateMessageRequest,
  ConversationListResponse,
  MessageListResponse,
  SseEvent,
} from './model/assistant-api.model';

@Injectable({
  providedIn: 'root',
})
export class ConversationsService {
  private http = inject(HttpClient);
  private authService = inject(AuthService);
  private baseUrl = environment.assistantApiUrl;

  /**
   * Create a new conversation and send the first message.
   * Returns an Observable that emits parsed SSE events as they arrive.
   */
  createConversation(message: CreateMessageRequest): Observable<SseEvent> {
    return this.streamPost(`${this.baseUrl}/assistant/conversations`, message);
  }

  /**
   * Send messages to an existing conversation.
   * Returns an Observable that emits parsed SSE events.
   */
  sendMessage(conversationId: string, messages: CreateMessageRequest[]): Observable<SseEvent> {
    return this.streamPost(
      `${this.baseUrl}/assistant/conversations/${encodeURIComponent(conversationId)}/messages`,
      messages
    );
  }

  listConversations(limit = 10, offset = 0): Observable<ConversationListResponse> {
    const params = new HttpParams()
      .set('limit', limit.toString())
      .set('offset', offset.toString());

    return this.http.get<ConversationListResponse>(
      `${this.baseUrl}/assistant/conversations`,
      { params }
    );
  }

  listMessages(conversationId: string, limit = 20, offset = 0): Observable<MessageListResponse> {
    const params = new HttpParams()
      .set('limit', limit.toString())
      .set('offset', offset.toString());

    return this.http.get<MessageListResponse>(
      `${this.baseUrl}/assistant/conversations/${encodeURIComponent(conversationId)}/messages`,
      { params }
    );
  }

  // ---------------------------------------------------------------------------
  // SSE streaming via fetch() + ReadableStream
  // ---------------------------------------------------------------------------

  private streamPost(url: string, body: unknown): Observable<SseEvent> {
    return this.authService.getToken$().pipe(
      switchMap(token => this.doStreamPost(url, body, token)),
    );
  }

  private doStreamPost(url: string, body: unknown, token: string): Observable<SseEvent> {
    return new Observable<SseEvent>((subscriber) => {
      const controller = new AbortController();

      fetch(url, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify(body),
        signal: controller.signal,
      })
        .then(async (response) => {
          if (!response.ok) {
            const errorText = await response.text();
            subscriber.error(new Error(`HTTP ${response.status}: ${errorText}`));
            return;
          }

          const reader = response.body?.getReader();
          if (!reader) {
            subscriber.error(new Error('Response body is not readable'));
            return;
          }

          const decoder = new TextDecoder();
          let buffer = '';

          while (true) {
            const { done, value } = await reader.read();
            if (done) break;

            buffer += decoder.decode(value, { stream: true });
            const lines = buffer.split('\n');
            buffer = lines.pop() ?? '';

            for (const line of lines) {
              const trimmed = line.trim();
              if (!trimmed.startsWith('data:')) continue;

              const jsonStr = trimmed.slice(5).trim();
              if (!jsonStr) continue;

              try {
                const event = JSON.parse(jsonStr) as SseEvent;
                subscriber.next(event);
              } catch {
                // Ignore malformed JSON lines
              }
            }
          }

          // Process remaining buffer
          if (buffer.trim().startsWith('data:')) {
            const jsonStr = buffer.trim().slice(5).trim();
            if (jsonStr) {
              try {
                const event = JSON.parse(jsonStr) as SseEvent;
                subscriber.next(event);
              } catch {
                // Ignore
              }
            }
          }

          subscriber.complete();
        })
        .catch((err) => {
          if (err.name !== 'AbortError') {
            subscriber.error(err);
          }
        });

      return () => controller.abort();
    });
  }
}
