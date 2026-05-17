import { Routes } from '@angular/router';
import { LoginComponent } from '@app/components/login-component/login-component';
import { authGuard } from '@app/guards/auth.guard';
import { ConversationsComponent } from './components/conversations/conversations-component/conversations-component';

export const routes: Routes = [
    {
        path: 'app',
        canActivate: [authGuard],
        children: [
            {
                path: '',
                loadComponent: () => import('./components/home/home-component').then(m => m.HomeComponent),
            },
            {
                path: ':assistantId',
                component: ConversationsComponent,
                children: [
                    {
                        path: '',
                        loadComponent: () => import('./components/conversations/new-conversation-component/new-conversation-component').then(m => m.NewConversationComponent),
                    },
                    {
                        path: ':conversationId',
                        loadComponent: () => import('./components/conversations/conversation-chat-component/conversation-chat-component').then(m => m.ConversationChatComponent),
                    }
                ]
            },
        ]
    },
    {
        path: 'login',
        component: LoginComponent
    },
    {
        path: 'widgets',
        canActivate: [authGuard],
        loadComponent: () => import('./components/widget-showcase/widget-showcase').then(m => m.WidgetShowcaseComponent),
    },
    {
        path: '**',
        redirectTo: 'app'
    }
];
