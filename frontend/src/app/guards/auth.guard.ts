/**
 * authGuard — bloquea rutas privadas si no hay sesión activa.
 *
 * Espera a que `AuthService.initialize()` termine (vía `provideAppInitializer`),
 * por lo que cuando este guard corre, el estado es ya estable.
 */

import { CanActivateFn, Router } from '@angular/router';
import { inject } from '@angular/core';
import { AuthService } from '../services/auth.service';

export const authGuard: CanActivateFn = () => {
  const auth = inject(AuthService);
  const router = inject(Router);
  if (auth.isAuthenticated()) {
    return true;
  }
  return router.createUrlTree(['/login']);
};
