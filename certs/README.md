# Database CA certificate

`config/vercel.py` loads `mysql-ca.pem` from this directory to verify the cloud MySQL server certificate and hostname.

When configuring a different database service, obtain its public CA certificate from the provider and replace `mysql-ca.pem` before deploying or running cloud management commands. The CA certificate is public and contains no database password or private key.

Store actual database credentials in the ignored `.env.vercel` file for local management commands and in the deployment environment for the hosted application. Never commit private keys or connection credentials. See [deployment configuration](../docs/DEPLOYMENT.md).
