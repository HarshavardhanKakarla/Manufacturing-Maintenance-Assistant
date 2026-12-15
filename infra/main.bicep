@description('Globally unique name for the Azure App Service.')
param appName string

@description('Azure region for the app and its plan.')
param location string = resourceGroup().location

@description('Google OAuth client ID for the App Service authentication provider.')
param googleClientId string

@secure()
@description('Google OAuth client secret.')
param googleClientSecret string

@secure()
@description('OpenAI API key used by the assistant.')
param openAiApiKey string

@secure()
@description('Long, random Flask session signing key.')
param flaskSecretKey string

@description('Google Workspace email domain allowed to sign in, without the @ prefix.')
param allowedEmailDomain string = ''

@description('Comma-separated email addresses allowed to index shared documents.')
param documentAdminEmails string

resource plan 'Microsoft.Web/serverfarms@2022-09-01' = {
  name: '${appName}-plan'
  location: location
  kind: 'linux'
  sku: {
    name: 'B1'
    tier: 'Basic'
    size: 'B1'
    family: 'B'
    capacity: 1
  }
  properties: {
    reserved: true
  }
}

resource app 'Microsoft.Web/sites@2022-09-01' = {
  name: appName
  location: location
  kind: 'app,linux'
  properties: {
    serverFarmId: plan.id
    httpsOnly: true
    siteConfig: {
      linuxFxVersion: 'PYTHON|3.12'
      appCommandLine: 'gunicorn --bind=0.0.0.0 --timeout 120 --workers 2 app:app'
      alwaysOn: true
      ftpsState: 'Disabled'
      minTlsVersion: '1.2'
      healthCheckPath: '/healthz'
      appSettings: [
        {
          name: 'APP_ENV'
          value: 'production'
        }
        {
          name: 'APP_SERVICE_AUTH_ENABLED'
          value: 'true'
        }
        {
          name: 'ALLOWED_EMAIL_DOMAIN'
          value: allowedEmailDomain
        }
        {
          name: 'DOCUMENT_ADMIN_EMAILS'
          value: documentAdminEmails
        }
        {
          name: 'DATABASE_PATH'
          value: '/home/data/assistant.sqlite3'
        }
        {
          name: 'TRUSTED_HOSTS'
          value: '${appName}.azurewebsites.net'
        }
        {
          name: 'FLASK_SECRET_KEY'
          value: flaskSecretKey
        }
        {
          name: 'OPENAI_API_KEY'
          value: openAiApiKey
        }
        {
          name: 'GOOGLE_CLIENT_SECRET'
          value: googleClientSecret
        }
        {
          name: 'WEBSITES_ENABLE_APP_SERVICE_STORAGE'
          value: 'true'
        }
        {
          name: 'SCM_DO_BUILD_DURING_DEPLOYMENT'
          value: 'true'
        }
        {
          name: 'PYTHONUNBUFFERED'
          value: '1'
        }
      ]
    }
  }
}

resource authSettings 'Microsoft.Web/sites/config@2022-09-01' = {
  name: '${app.name}/authsettingsV2'
  properties: {
    platform: {
      enabled: true
      runtimeVersion: '~1'
    }
    globalValidation: {
      requireAuthentication: true
      unauthenticatedClientAction: 'RedirectToLoginPage'
      excludedPaths: [
        '/healthz'
      ]
    }
    identityProviders: {
      google: {
        enabled: true
        registration: {
          clientId: googleClientId
          clientSecretSettingName: 'GOOGLE_CLIENT_SECRET'
        }
      }
    }
    login: {
      tokenStore: {
        enabled: true
      }
    }
  }
}

output appUrl string = 'https://${app.properties.defaultHostName}'
