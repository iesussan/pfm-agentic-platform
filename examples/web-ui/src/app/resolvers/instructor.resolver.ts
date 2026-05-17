import { ResolveFn } from '@angular/router';
import { inject } from '@angular/core';
import {  of } from 'rxjs';
import { MsalService } from '@azure/msal-angular';

export interface InstructorAccount {
  homeAccountId: string | undefined;
  name: string;
  email: string;
  initials: string;
}
/**
 * Resolves workshop detail before navigating to the workshop component or else null resulting
 * in a not found state.
 * @param route 
 * @param state 
 * @returns 
 */
export const instructorResolver: ResolveFn<InstructorAccount | null> = async (route, state) => {
  const msalService = inject(MsalService);
  
  try {
    await msalService.instance.initialize();
    const accounts = msalService.instance.getAllAccounts();
    const account = accounts.length > 0 ? accounts[0] : null;
    if(account == null) {
      return null;
    }
    const homeAccountId = account?.homeAccountId;
    const name = account?.name || 'Usuario';
    const email = account?.username || '';
    const initials = name.split(' ').map(n => n.charAt(0)).join('').substring(0, 2).toUpperCase();
    return {
      homeAccountId,
      name,
      email,
      initials
    } as InstructorAccount;
  } catch (error) {
    console.error('Error loading workshop:', error);
    return null;
  }
};