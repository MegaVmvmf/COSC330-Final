# Systems Programming Integration: Python, Lua, Neo4j, Linux `systemd`, TCP Sockets, and AWS (EC2 & S3)

A four-part systems programming project demonstrating the integration of modular Python libraries, embedded Lua scripting (`lupa`), graph database persistence (`Neo4j`), Linux background daemon management (`systemd`), custom TCP socket file transfers, and cloud object storage (`AWS S3` via `boto3` and IAM roles).



Architecture Overview

* **Python (`mylib`, `shell.py`, `service_worker.py`, `server.py`, `client.py`, `s3_transfer.py`):** Implements core mathematical operations, interactive CLI menus, background workers, TCP socket framing with SHA-256 verification, and AWS S3 SDK calls.
* **Lua (`*.lua`):** Embedded via `lupa` to externalize configuration, enforce validation policies (file extensions, size limits, IP rules), extend application logic, and format event records without modifying Python source code.
* **Neo4j (`bolt://localhost:7687`):** Persists execution histories, `systemd` lifecycle events, EC2-to-EC2 file transfer logs, and S3 upload/download records as connected graph nodes and relationships.
* **Linux `systemd` (`myshell.service`):** Supervises the background worker as an OS daemon with automatic boot startup and `journalctl` logging.
* **AWS Infrastructure (EC2, VPC, Security Groups, IAM, S3):** Hosts the compute instances, secures inter-instance TCP socket communication, and provides temporary credentials via IMDSv2 for S3 operations.


Repository Structure

text
project/
├── mylib/
│   ├── __init__.py             # Part 1: Reusable library exports
│   └── operations.py           # Part 1: Core add, subtract, and product functions
├── main.lua                    # Part 1: Lua configuration & function extensions
├── ops_extension.lua           # Part 1: Standalone Lua batch script invoking Python
├── shell.py                    # Part 1: Interactive calculator shell + Neo4j logging
├── myshell.service             # Part 2: systemd unit file (/etc/systemd/system/)
├── service_config.lua          # Part 2: Lua daemon schedule, mode & event formatter
├── service_worker.py           # Part 2: Background systemd service + Neo4j logging
├── transfer_config.lua         # Part 3: Lua socket settings, IP & extension validator
├── server.py                   # Part 3: TCP file-transfer server + SHA-256 + Neo4j
├── client.py                   # Part 3: TCP file-transfer client
├── s3_config.lua               # Part 4: Lua S3 bucket, filename & extension whitelist
├── s3_transfer.py              # Part 4: EC2-to-S3 boto3 workflow + IMDSv2 + Neo4j
└── README.md


Prerequisites & Environment Setup

1. System Packages & Python Virtual Environment (Ubuntu EC2)
bash
sudo apt update
sudo apt install -y python3 python3-pip python3-venv curl gnupg

mkdir -p /home/ubuntu/project/mylib
cd /home/ubuntu/project

python3 -m venv venv
source venv/bin/activate
pip install lupa neo4j boto3 requests

2. Install & Configure Neo4j (with Swap Memory for `t2.micro` / `t3.micro`)
bash
# Add 2 GB swap file to prevent Linux OOM-killer on 1 GB RAM instances
sudo fallocate -l 2G /swapfile
sudo chmod 600 /swapfile
sudo mkswap /swapfile
sudo swapon /swapfile
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab

#Install Neo4j Community Edition
curl -fsSL https://neo4j.com | sudo gpg --dearmor -o /usr/share/keyrings/neo4j-archive-keyring.gpg
echo "deb [signed-by=/usr/share/keyrings/neo4j-archive-keyring.gpg] https://neo4j.com stable latest" | sudo tee /etc/apt/sources.list.d/neo4j.list
sudo apt update && sudo apt install -y neo4j

 Cap Neo4j memory usage for micro instances
sudo bash -c 'cat << EOF >> /etc/neo4j/neo4j.conf
server.memory.heap.initial_size=192m
server.memory.heap.max_size=256m
server.memory.pagecache.size=64m
EOF'

 Enable, start, and set your Neo4j password (default login: neo4j / neo4j)
sudo systemctl enable neo4j
sudo systemctl start neo4j
sleep 15
cypher-shell -u neo4j -p neo4j
> **Note:** Update `NEO4J_AUTH = ("neo4j", "YOUR_PASSWORD")` in `shell.py`, `service_worker.py`, `server.py`, and `s3_transfer.py` to match the password you set in `cypher-shell`.



## Part 1: Interactive Shell with Reusable Library, Lua, and Neo4j

### Description
* **`mylib/`** encapsulates `add`, `subtract`, and `product` as an importable Python package.
* **`main.lua` & `ops_extension.lua`** modify calculation outputs (e.g., applying bonuses/offsets) and call Python functions directly via `lupa`, supporting hot-reloading without restarting the shell.
* **Graph Model:** `(:User)-[:PERFORMED]->(:Operation)-[:PRODUCED]->(:Result)`

Run Instructions
bash
cd /home/ubuntu/project
source venv/bin/activate
python3 shell.py

Verify in Neo4j
cypher
MATCH (u:User)-[:PERFORMED]->(o:Operation)-[:PRODUCED]->(r:Result)
RETURN u.name AS User, o.name AS Operation, o.inputs AS Inputs,
       r.value AS Result, o.execution_time_ms AS DurationMs, o.timestamp AS Time
ORDER BY o.timestamp DESC;


Part 2: Linux `systemd` Service with Lua and Neo4j Integration

Description
* **`myshell.service`** runs `service_worker.py` in the background after `neo4j.service` starts.
* **`service_config.lua`** defines execution intervals, active math operations (`add`, `subtract`, `multiply`), log levels, and formats lifecycle events (`STARTUP`, `TASK_EXECUTION`, `ERROR`, `SHUTDOWN`) prior to Neo4j insertion.
* **Graph Model:** `(:Service)-[:GENERATED]->(:ServiceEvent)`

 Run Instructions
bash
# Install unit file and start service
sudo cp /home/ubuntu/project/myshell.service /etc/systemd/system/myshell.service
sudo systemctl daemon-reload
sudo systemctl enable myshell.service
sudo systemctl start myshell.service

# Check service status and logs
sudo systemctl status myshell.service --no-pager
sudo journalctl -u myshell.service -n 20 --no-pager

# Hot-swap behavior via Lua without editing Python
sed -i 's/operation_mode = "multiply"/operation_mode = "add"/' /home/ubuntu/project/service_config.lua
sleep 12
sudo journalctl -u myshell.service -n 10 --no-pager

# Stop and disable when finished
sudo systemctl stop myshell.service
sudo systemctl disable myshell.service

Verify in Neo4j
```cypher
MATCH (s:Service)-[:GENERATED]->(e:ServiceEvent)
RETURN s.name AS Service, e.type AS EventType, e.status AS Status,
       e.message AS Message, e.critical AS Critical, e.timestamp AS Time
ORDER BY e.timestamp DESC;
```

---

Part 3: EC2-to-EC2 Communication (TCP Sockets, Lua, and Neo4j)

Description
* **Framing & Integrity:** Uses a 4-byte length-prefixed JSON metadata header (`!I`) followed by raw file bytes (up to 10 MB) and verifies integrity using **SHA-256** checksums.
* **`transfer_config.lua`** validates allowed file extensions (`.txt`, `.csv`, `.json`, `.log`), file size limits, IP rules, and prepends `received_` to saved files.
* **AWS Security Group Rule:** Allow inbound **TCP Port `9000`** from your VPC CIDR / Security Group (or Client EC2 IP).
* **Graph Model:** `(:Client)-[:SENT]->(:File)-[:RECEIVED_BY]->(:Server)` and `(:TransferEvent)-[:RECORDED_FOR]->(:File)`

Run Instructions
1. Update `server_public_ip` (or `server_private_ip`) in `transfer_config.lua` on both instances to point to **Instance A**.
2. **On Instance A (Server):**
   bash
   cd /home/ubuntu/project
   source venv/bin/activate
   python3 server.py
   
3. On Instance B (Client):**
   bash
   cd /home/ubuntu/project
   source venv/bin/activate
   echo "Hello from Client EC2!" > file1.txt
   python3 client.py file1.txt
   
4. **Verify on Instance A:**
   bash
   cat /home/ubuntu/project/received_files/received_file1.txt
  

Verify in Neo4j
cypher
MATCH (c:Client)-[:SENT]->(f:File)-[:RECEIVED_BY]->(s:Server),
      (te:TransferEvent)-[:RECORDED_FOR]->(f)
RETURN coalesce(c.public_ip, c.private_ip) AS ClientIP,
       coalesce(s.public_ip, s.private_ip) AS ServerIP,
       f.filename AS File, f.size_bytes AS SizeBytes,
       f.checksum AS SHA256, te.status AS Status, te.timestamp AS Time
ORDER BY te.timestamp DESC;

---

Part 4: EC2-to-S3 Cloud Storage (`boto3`, IAM Roles, Lua, and Neo4j)

 Description
* **Zero Hardcoded Credentials:** Uses an **EC2 IAM Role** granting `s3:PutObject`, `s3:GetObject`, and `s3:ListBucket` on the target S3 bucket. `boto3` retrieves rotating STS credentials via **IMDSv2** (`169.254.169.254`).
* **`s3_config.lua`** defines the S3 bucket name, source/destination filenames (`output.txt` $\rightarrow$ `downloaded_output.txt`), and permitted file extensions.
* **Graph Model:** `(:EC2Instance)-[:UPLOADED]->(:File)-[:STORED_IN]->(:S3Bucket)` and `(:EC2Instance)-[:DOWNLOADED]->(:File)`

 Run Instructions
1. Attach an IAM Role with S3 permissions to your EC2 instance in the AWS Console.
2. Set `bucket_name` in `s3_config.lua` to your S3 bucket name.
3. Run the transfer workflow:
   bash
   cd /home/ubuntu/project
   source venv/bin/activate
   python3 s3_transfer.py
   cat /home/ubuntu/project/downloaded_output.txt
   

### Verify in Neo4j
cypher
MATCH (ec2:EC2Instance)-[r]->(f:File)-[:STORED_IN]->(b:S3Bucket)
RETURN ec2.instance_id AS InstanceID, type(r) AS Action,
       b.name AS Bucket, f.filename AS File,
       f.size_bytes AS SizeBytes, f.status AS Status, f.timestamp AS Time
