import pg8000.native
import json
import boto3
import pymysql
from pymysql.constants.CLIENT import MULTI_STATEMENTS

def get_secret(secret_name,region_name):
    session = boto3.session.Session()
    client = session.client(
        service_name='secretsmanager',
        region_name=region_name
        )
    response = client.get_secret_value(
        SecretId=secret_name
        )
    secret = response['SecretString']
    credentials = json.loads(secret)
    return credentials

def lambda_handler(event, context):
    rds = boto3.client("rds")

    user = event["detail"]["requestParameters"]["userName"]
    userGroup = event["detail"]["requestParameters"]["groupName"]
    userGroup = userGroup.split("-db-")
    rdsName = userGroup[0]
    dbName,dbRole = userGroup[1].rsplit("-",1)
    dbName = dbName.replace("-","_")
    eventName = event["detail"]["eventName"]
    print(user,rdsName,dbName,dbRole,eventName)

    try: 
        rds_instance = rds.describe_db_instances(DBInstanceIdentifier=rdsName)
        rds_instance = rds_instance["DBInstances"][0]
        dbEndpoint = rds_instance["Endpoint"]["Address"]
        dbPort = rds_instance["Endpoint"]["Port"]
    except: 
        rds_instance = rds.describe_db_clusters(DBClusterIdentifier=rdsName)
        rds_instance = rds_instance["DBClusters"][0]
        dbEndpoint = rds_instance["Endpoint"]
        dbPort = rds_instance["Port"]

    dbUsername = rds_instance["MasterUsername"]
    dbEngine = rds_instance["Engine"]
    dbSecretsArn = rds_instance["MasterUserSecret"]["SecretArn"]
    secretRegion = dbSecretsArn.split(":")[3]
    print(dbEndpoint,dbUsername,dbEngine,secretRegion)
    
    credentials = get_secret(dbSecretsArn,secretRegion)

    if "postgres" in dbEngine:
        conn = pg8000.native.Connection(
            user     = dbUsername,
            host     = dbEndpoint,
            port     = dbPort,
            database = dbName,
            password = credentials["password"]
        )
        if eventName == "AddUserToGroup":
            try:
                conn.run(f'''CREATE ROLE {dbName}_ro;
                            GRANT rds_iam TO {dbName}_ro;
                            GRANT CONNECT ON DATABASE {dbName} TO {dbName}_ro;
                            DO $$
                            DECLARE
                                schema_var TEXT;
                            BEGIN
                                FOR schema_var IN
                                    SELECT schema_name
                                    FROM information_schema.schemata
                                    WHERE schema_name NOT IN ('pg_catalog', 'information_schema')
                                LOOP
                                    EXECUTE format('GRANT USAGE ON SCHEMA %I TO {dbName}_ro;',schema_var);
                                    EXECUTE format('GRANT SELECT ON ALL TABLES IN SCHEMA %I TO {dbName}_ro;',schema_var);
                                    EXECUTE format('GRANT SELECT ON ALL SEQUENCES IN SCHEMA %I TO {dbName}_ro;',schema_var);
                                    EXECUTE format('ALTER DEFAULT PRIVILEGES IN SCHEMA %I GRANT SELECT ON TABLES TO {dbName}_ro;',schema_var);
                                    EXECUTE format('ALTER DEFAULT PRIVILEGES IN SCHEMA %I GRANT SELECT ON SEQUENCES TO {dbName}_ro;',schema_var);
                                END LOOP;
                            END $$;
                            CREATE ROLE {dbName}_rw;
                            GRANT rds_iam TO {dbName}_rw;
                            GRANT CONNECT ON DATABASE {dbName} TO {dbName}_rw;
                            DO $$
                            DECLARE
                                schema_var TEXT;
                            BEGIN
                                FOR schema_var IN
                                    SELECT schema_name
                                    FROM information_schema.schemata
                                    WHERE schema_name NOT IN ('pg_catalog', 'information_schema')
                                LOOP
                                    EXECUTE format('GRANT USAGE ON SCHEMA %I TO {dbName}_rw;',schema_var);
                                    EXECUTE format('GRANT ALL PRIVILEGES ON ALL TABLES IN SCHEMA %I TO {dbName}_rw;',schema_var);
                                    EXECUTE format('GRANT ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA %I TO {dbName}_rw;',schema_var);
                                    EXECUTE format('ALTER DEFAULT PRIVILEGES IN SCHEMA %I GRANT ALL PRIVILEGES ON TABLES TO {dbName}_rw;',schema_var);
                                    EXECUTE format('ALTER DEFAULT PRIVILEGES IN SCHEMA %I GRANT ALL PRIVILEGES ON SEQUENCES TO {dbName}_rw;',schema_var);
                                END LOOP;
                            END $$;
                ''')
            except Exception as e:
                print("The error is: ",e)
            try:
                conn.run(f"CREATE USER {user};")
            except Exception as e:
                print("The error is: ",e)
            conn.run(f'GRANT {dbName}_{dbRole} TO {user};')
            print(f"Added User: {user}")
            print(f'psql "host={dbEndpoint} dbname={dbName} user={user} port={dbPort} password=$(aws rds generate-db-auth-token --hostname {dbEndpoint} --port {dbPort} --region {secretRegion} --username {user}) sslmode=require"')
        elif eventName == "RemoveUserFromGroup":
            conn.run(f'''REVOKE {dbName}_{dbRole} FROM {user};
                        DO $$
                        BEGIN
                            IF NOT EXISTS (
                                SELECT 1
                                FROM pg_auth_members
                                WHERE member = (SELECT oid FROM pg_roles WHERE rolname = '{user}')
                            ) AND NOT EXISTS (
                                SELECT 1
                                FROM pg_class
                                WHERE relowner = (SELECT oid FROM pg_roles WHERE rolname = '{user}')
                            ) THEN
                                EXECUTE 'DROP ROLE {user}';
                            END IF;
                        END $$;
            ''')
            print(f"Removed user: {user}")
        conn.close()

    elif "mysql" in dbEngine:
        conn = pymysql.connect( 
        host=dbEndpoint, 
        user=dbUsername,  
        password = credentials["password"], 
        db=dbName, 
        client_flag= MULTI_STATEMENTS
        ) 
        cur = conn.cursor() 
        if eventName == "AddUserToGroup":
            try:
                cur.execute(f'''CREATE ROLE '{dbName}_ro'@'%','{dbName}_rw'@'%';\
                                GRANT SELECT ON `{dbName}`.* TO '{dbName}_ro'@'%';\
                                GRANT ALL PRIVILEGES ON `{dbName}`.* TO '{dbName}_rw'@'%';
                ''')
            except Exception as e:
                print("The error is: ",e)
            try:
                cur.execute(f'''CREATE USER '{user}'@'%' IDENTIFIED WITH AWSAuthenticationPlugin AS 'RDS';\
                                ALTER USER '{user}'@'%' REQUIRE SSL;
                                SET DEFAULT ROLE ALL TO '{user}'@'%';
                ''')
            except Exception as e:
                print("The error is: ",e)
            cur.execute(f"GRANT '{dbName}_{dbRole}' TO '{user}'@'%';")
            print(f"Added User: {user}")
        elif eventName == "RemoveUserFromGroup":
            cur.execute(f"REVOKE '{dbName}_{dbRole}' FROM '{user}'@'%';")
            cur.execute(f'''SELECT COUNT(*)
                            FROM mysql.role_edges
                            WHERE to_user = '{user}' AND to_host = '%';''')
            countRoles=cur.fetchall()
            countRoles=countRoles[0][0]
            if not countRoles:
                cur.execute(f"DROP USER {user};")
                print(f"Removed user: {user}")
        conn.close() 
        print(f'mysql --host={dbEndpoint} --port={dbPort} --ssl --user={user} --password=$(aws rds generate-db-auth-token --hostname {dbEndpoint} --port {dbPort} --region {secretRegion} --username {user})')