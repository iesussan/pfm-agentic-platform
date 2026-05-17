export const environment = {
  production: false,
  assistantApiUrl: 'http://localhost:8000',
  msal: {
    clientId: '9286f9ef-6a7a-43c6-87e9-d32b243db10e',
    authority: 'https://login.microsoftonline.com/e325fd85-5068-43a4-b9d0-ff74c2e25df7',
    redirectUri: 'http://localhost:4200',
    postLogoutRedirectUri: 'http://localhost:4200'
  }
};