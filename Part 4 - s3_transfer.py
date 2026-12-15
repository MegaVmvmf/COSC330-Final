import datetime
import os
import platform
import boto3
import requests
from botocore.exceptions import ClientError, NoCredentialsError
from lupa import LuaRuntime
from neo4j import GraphDatabase

NEO4J_URI = "bolt://localhost:7687"
NEO4J_AUTH = ("neo4j", "JAc-81106C:)(")  # Replace with your Neo4j password


def get_ec2_instance_id() -> str:
    """Retrieve EC2 instance ID via IMDSv2."""
    try:
        token_resp = requests.put(
            "http://169.254.169",
            headers={"X-aws-ec2-metadata-token-ttl-seconds": "21600"},
            timeout=2,
        )
        token_resp.raise_for_status()
        meta_resp = requests.get(
            "http://169.254.169",
            headers={"X-aws-ec2-metadata-token": token_resp.text},
            timeout=2,
        )
        meta_resp.raise_for_status()
        return meta_resp.text.strip()
    except Exception:
        return platform.node()


class S3Neo4jLogger:
    def __init__(self, uri: str, auth: tuple):
      self.driver = GraphDatabase.driver(uri, auth=auth)

    def log_s3_operation(self, instance_id: str, bucket: str, filename: str,
                         file_size: int, operation: str, status: str, summary: str):
        rel_type = "UPLOADED" if operation == "UPLOAD" else "DOWNLOADED"
        query = f"""
        MERGE (ec2:EC2Instance {{instance_id: $instance_id}})
        MERGE (b:S3Bucket {{name: $bucket}})
        CREATE (f:File {{
            filename: $filename,
            size_bytes: $file_size,
            operation: $operation,
            status: $status,
            summary: $summary,
            timestamp: datetime()
        }})
        CREATE (ec2)-[:{rel_type}]->(f)
        CREATE (f)-[:STORED_IN]->(b)
        """
        try:
            with self.driver.session() as session:
                session.run(
                    query,
                    instance_id=instance_id,
                    bucket=bucket,
                    filename=filename,
                    file_size=file_size,
                    operation=operation,
                    status=status,
                    summary=summary,
                )
            print(f"[Neo4j] Recorded S3 {operation} ({status}) for '{filename}'.")
        except Exception as e:
            print(f"[Neo4j Warning] Failed to record S3 operation: {e}")
          def close(self):
        self.driver.close()


def load_lua():
    lua = LuaRuntime(unpack_returned_tuples=True)
    with open("/home/ubuntu/project/s3_config.lua", "r", encoding="utf-8") as f:
        lua.execute(f.read())
    return lua


def create_local_report(filepath: str, instance_id: str):
    now = datetime.datetime.now(datetime.timezone.utc).isoformat()
    content = (
        f"=== EC2 System Report ===\n"
        f"Timestamp (UTC): {now}\n"
        f"EC2 Instance ID: {instance_id}\n"
        f"Hostname:        {platform.node()}\n"
        f"OS / Kernel:     {platform.system()} {platform.release()}\n"
        f"Architecture:    {platform.machine()}\n"
    )
    with open(filepath, "w", encoding="utf-8") as f:
        f.write(content)
    print(f"[Local] Created '{filepath}' ({os.path.getsize(filepath)} bytes).")


def main():
    lua = load_lua()
    cfg = lua.globals().s3_config
    bucket = cfg.bucket_name
    region = cfg.region
    src_file = cfg.source_filename
    s3_key = cfg.s3_object_key
    dl_file = cfg.downloaded_filename
  instance_id = get_ec2_instance_id()
    db = S3Neo4jLogger(NEO4J_URI, NEO4J_AUTH)

    # Initialize boto3 S3 client using EC2 IAM Role credentials (no hardcoded keys)
    s3 = boto3.client("s3", region_name=region)

    try:
        # 1. Create output.txt with timestamp & system info
        create_local_report(src_file, instance_id)
        src_size = os.path.getsize(src_file)

        # 2. Validate upload via Lua policy
        permitted, reason = lua.globals().is_file_permitted(src_file)
        print(f"[Lua Policy] {reason}")
        if not permitted:
            summary = lua.globals().format_s3_event("UPLOAD", src_file, bucket, "REJECTED", src_size)
            db.log_s3_operation(instance_id, bucket, src_file, src_size, "UPLOAD", "REJECTED", summary)
            return

        # 3. Upload file to S3
        try:
            s3.upload_file(src_file, bucket, s3_key)
            print(f"[S3 Upload] Uploaded '{src_file}' -> s3://{bucket}/{s3_key}")
            summary = lua.globals().format_s3_event("UPLOAD", s3_key, bucket, "SUCCESS", src_size)
            db.log_s3_operation(instance_id, bucket, s3_key, src_size, "UPLOAD", "SUCCESS", summary)
        except (ClientError, NoCredentialsError) as e:
            print(f"[S3 Upload Error] {e}")
            summary = lua.globals().format_s3_event("UPLOAD", s3_key, bucket, "FAILED", src_size)
            db.log_s3_operation(instance_id, bucket, s3_key, src_size, "UPLOAD", "FAILED", summary)
            return

        # 4. List contents of the S3 bucket
        print(f"\n[S3 List] Contents of bucket '{bucket}':")
        resp = s3.list_objects_v2(Bucket=bucket)
      for obj in resp.get("Contents", []):
            print(f"  - {obj['Key']} ({obj['Size']} bytes, LastModified: {obj['LastModified']})")

        # 5. Download uploaded file under a new filename (downloaded_output.txt)
        dl_permitted, dl_reason = lua.globals().is_file_permitted(dl_file)
        if not dl_permitted:
            print(f"[Lua Policy] {dl_reason}")
            return

        try:
            s3.download_file(bucket, s3_key, dl_file)
            dl_size = os.path.getsize(dl_file)
            print(f"\n[S3 Download] Downloaded s3://{bucket}/{s3_key} -> '{dl_file}' ({dl_size} bytes)")
            summary = lua.globals().format_s3_event("DOWNLOAD", dl_file, bucket, "SUCCESS", dl_size)
            db.log_s3_operation(instance_id, bucket, dl_file, dl_size, "DOWNLOAD", "SUCCESS", summary)
        except (ClientError, NoCredentialsError) as e:
            print(f"[S3 Download Error] {e}")
            summary = lua.globals().format_s3_event("DOWNLOAD", dl_file, bucket, "FAILED", 0)
            db.log_s3_operation(instance_id, bucket, dl_file, 0, "DOWNLOAD", "FAILED", summary)

    finally:
        db.close()


if __name__ == "__main__":
    main()
