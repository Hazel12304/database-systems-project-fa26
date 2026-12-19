# =====================================================================
# Project Part 2 - Deploy the hybrid data platform to Microsoft Azure
#   * ADLS Gen2 storage account = data lake (raw / cleansed / curated / documents)
#   * Azure Database for PostgreSQL Flexible Server = Enterprise TDS with the 31-table schema
# Only these two services are created. Data Factory, Databricks, Synapse, Purview and
# Power BI appear in the reference architecture but are NOT deployed (they are billed
# per hour / per unit and are not needed to store and manage this small lake).
# Prerequisites: Azure CLI (https://aka.ms/installazurecliwindows), psql client, an Azure
# subscription (e.g. "Azure for Students"). Run from the Part2 folder in PowerShell.
# Cost: PostgreSQL B1ms + 32 GB storage + 7-day local backup is inside the 12-month free
# allowance (750 h/month); the ~50 MB lake costs a few cents. Delete everything when done:
#   az group delete -n $RG --yes --no-wait
# =====================================================================
$ErrorActionPreference = 'Stop'

$RG       = 'rg-insurance-hybrid'
$LOC      = 'eastus'
$SUFFIX   = (Get-Random -Maximum 99999)
$STORAGE  = "insurlake$SUFFIX"                 # 3-24 lowercase letters/digits, globally unique
$PGSERVER = "insur-tds-$SUFFIX"
$PGADMIN  = 'pgadmin'
$PGDB     = 'insurance'
$PGPASS   = Read-Host -AsSecureString 'Choose a PostgreSQL admin password'
$PGPASS_PLAIN = [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($PGPASS))

az login | Out-Null
az group create -n $RG -l $LOC | Out-Null

# ---------- 1. Data lake (ADLS Gen2 = StorageV2 + hierarchical namespace) ----------
az storage account create -n $STORAGE -g $RG -l $LOC --sku Standard_LRS --kind StorageV2 `
   --hns true --min-tls-version TLS1_2 --allow-blob-public-access false | Out-Null
$KEY = az storage account keys list -n $STORAGE -g $RG --query '[0].value' -o tsv
foreach ($fs in 'raw','cleansed','curated','documents') {
  az storage fs create -n $fs --account-name $STORAGE --account-key $KEY | Out-Null
}
# upload each local zone into its file system (container)
foreach ($fs in 'raw','cleansed','curated','documents') {
  az storage fs directory upload -f $fs --account-name $STORAGE --account-key $KEY `
     -s ".\datalake\$fs\*" --recursive | Out-Null
}
# lifecycle rule: move raw files to the cool tier after 30 days, archive after 180 days
@'
{"rules":[{"enabled":true,"name":"raw-aging","type":"Lifecycle","definition":{
  "filters":{"blobTypes":["blockBlob"],"prefixMatch":["raw/"]},
  "actions":{"baseBlob":{"tierToCool":{"daysAfterModificationGreaterThan":30},
                         "tierToArchive":{"daysAfterModificationGreaterThan":180}}}}}]}
'@ | Set-Content -Encoding utf8 .\azure\lifecycle.json
az storage account management-policy create --account-name $STORAGE -g $RG --policy '@azure/lifecycle.json' | Out-Null

# ---------- 2. Enterprise TDS (PostgreSQL Flexible Server) ----------
az postgres flexible-server create -g $RG -n $PGSERVER -l $LOC --tier Burstable --sku-name Standard_B1ms `
   --storage-size 32 --version 16 --high-availability Disabled --backup-retention 7 --geo-redundant-backup Disabled `
   --storage-auto-grow Disabled --admin-user $PGADMIN --admin-password $PGPASS_PLAIN `
   --public-access (Invoke-RestMethod https://api.ipify.org) --yes | Out-Null
az postgres flexible-server db create -g $RG -s $PGSERVER -d $PGDB | Out-Null

$env:PGPASSWORD = $PGPASS_PLAIN
$CONN = "host=$PGSERVER.postgres.database.azure.com port=5432 dbname=$PGDB user=$PGADMIN sslmode=require"
psql $CONN -v ON_ERROR_STOP=1 -f .\schema\01_logical_schema.sql
psql $CONN -v ON_ERROR_STOP=1 -f .\schema\02_optimizations.sql
psql $CONN -v ON_ERROR_STOP=1 -f .\schema\03_load_curated.sql      # \copy from datalake\curated\*.csv

Write-Host "Data lake : https://$STORAGE.dfs.core.windows.net/"
Write-Host "TDS       : $PGSERVER.postgres.database.azure.com / $PGDB"
