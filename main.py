import os
import yaml
import pandas as pd
import logging
from datetime import datetime
from pathlib import Path
from typing import Dict, Any, Optional

from agents import DataCleaningAgent, AnomalyDetectionAgent, ReportGenerationAgent
from services import EmailService

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


class LogisticsExceptionAgentSystem:
    def __init__(self, config_path: str = "config.yaml"):
        logger.info("Initializing Logistics Exception Agent System...")

        with open(config_path, 'r', encoding='utf-8') as f:
            self.config = yaml.safe_load(f)

        self.data_cleaning_agent = DataCleaningAgent(
            self.config.get('data_cleaning', {})
        )
        self.anomaly_detection_agent = AnomalyDetectionAgent(
            self.config.get('anomaly_detection', {})
        )
        self.report_generation_agent = ReportGenerationAgent(
            self.config.get('report_generation', {})
        )
        self.email_service = EmailService(
            self.config.get('email', {})
        )

        self.data_config = self.config.get('data', {})
        self.output_dir = self.data_config.get('output_dir', 'data/output')

        logger.info("System initialization completed")

    def run(self, input_file: Optional[str] = None, send_email: bool = True) -> Dict[str, Any]:
        logger.info("=" * 60)
        logger.info("Starting Logistics Exception Agent Pipeline")
        logger.info("=" * 60)

        start_time = datetime.now()
        results = {
            "start_time": start_time.isoformat(),
            "pipeline_stages": {},
            "success": False,
            "error": None
        }

        try:
            if input_file is None:
                input_file = self._get_latest_input_file()

            if not input_file or not os.path.exists(input_file):
                raise FileNotFoundError(f"Input file not found: {input_file}")

            logger.info(f"Loading data from: {input_file}")
            df = pd.read_csv(input_file)
            logger.info(f"Loaded {len(df)} records")

            logger.info("\n[Stage 1/4] Data Cleaning Agent")
            cleaning_result = self.data_cleaning_agent.clean_data(df)
            results["pipeline_stages"]["data_cleaning"] = {
                "success": True,
                "accuracy": cleaning_result["report"]["accuracy"],
                "records_cleaned": len(cleaning_result["cleaned_data"])
            }
            logger.info(f"Data cleaning completed. Accuracy: {cleaning_result['report']['accuracy']:.2f}%")

            logger.info("\n[Stage 2/4] Anomaly Detection Agent")
            detection_result = self.anomaly_detection_agent.detect_anomalies(
                cleaning_result["cleaned_data"]
            )
            results["pipeline_stages"]["anomaly_detection"] = {
                "success": True,
                "anomalies_found": detection_result["report"]["anomalies_detected"],
                "categories": detection_result["report"]["category_distribution"]
            }
            logger.info(f"Anomaly detection completed. Found {detection_result['report']['anomalies_detected']} anomalies")

            logger.info("\n[Stage 3/4] Report Generation Agent")
            report_data = {
                "cleaning_report": cleaning_result["report"],
                "detection_report": detection_result["report"]
            }

            os.makedirs(self.output_dir, exist_ok=True)
            report_result = self.report_generation_agent.generate_reports(
                report_data,
                self.output_dir
            )
            results["pipeline_stages"]["report_generation"] = {
                "success": True,
                "files_generated": report_result["files"]
            }
            logger.info(f"Report generation completed: {report_result['files']}")

            logger.info("\n[Stage 4/4] Email Notification")
            if send_email:
                markdown_path = report_result["files"]["markdown"]
                excel_path = report_result["files"]["excel"]

                with open(markdown_path, 'r', encoding='utf-8') as f:
                    markdown_content = f.read()

                attachment_paths = [p for p in [markdown_path, excel_path] if p]
                email_result = self.email_service.send_report_email(
                    markdown_content,
                    attachment_paths
                )

                results["pipeline_stages"]["email_notification"] = email_result
                logger.info(f"Email notification: {'Success' if email_result['success'] else 'Failed'}")
            else:
                results["pipeline_stages"]["email_notification"] = {
                    "success": True,
                    "message": "Email disabled by configuration"
                }

            results["success"] = True
            end_time = datetime.now()
            results["end_time"] = end_time.isoformat()
            results["total_duration_seconds"] = (end_time - start_time).total_seconds()

            logger.info("\n" + "=" * 60)
            logger.info("Pipeline Completed Successfully!")
            logger.info(f"Total duration: {results['total_duration_seconds']:.2f} seconds")
            logger.info("=" * 60)

        except Exception as e:
            logger.error(f"Pipeline failed: {str(e)}", exc_info=True)
            results["success"] = False
            results["error"] = str(e)

        return results

    def _get_latest_input_file(self) -> Optional[str]:
        input_dir = self.data_config.get('input_dir', 'data/input')

        if not os.path.exists(input_dir):
            logger.warning(f"Input directory not found: {input_dir}")
            return None

        csv_files = list(Path(input_dir).glob("*.csv"))
        if not csv_files:
            logger.warning(f"No CSV files found in: {input_dir}")
            return None

        latest_file = max(csv_files, key=lambda p: p.stat().st_mtime)
        return str(latest_file)

    def run_with_autogen(self, input_file: Optional[str] = None) -> Dict[str, Any]:
        try:
            import autogen
        except ImportError:
            logger.error("AutoGen not installed. Run: pip install autogen==0.2.28")
            return {"error": "AutoGen not installed"}

        logger.info("Running with AutoGen multi-agent orchestration")

        user_proxy = autogen.UserProxyAgent(
            name="user_proxy",
            human_input_mode="NEVER",
            max_consecutive_auto_reply=10,
            code_execution_config={"work_dir": "coding"}
        )

        cleaning_agent = autogen.AssistantAgent(
            name="DataCleaningAgent",
            system_message="You are a data cleaning expert. Clean logistics data from CSV files.",
            llm_config={
                "model": self.config.get("llm", {}).get("model", "gpt-4"),
                "temperature": self.config.get("llm", {}).get("temperature", 0.3)
            }
        )

        detection_agent = autogen.AssistantAgent(
            name="AnomalyDetectionAgent",
            system_message="You are an anomaly detection expert. Identify stuck orders and classify exceptions.",
            llm_config={
                "model": self.config.get("llm", {}).get("model", "gpt-4"),
                "temperature": self.config.get("llm", {}).get("temperature", 0.3)
            }
        )

        report_agent = autogen.AssistantAgent(
            name="ReportGenerationAgent",
            system_message="You are a report generation expert. Create markdown and Excel reports.",
            llm_config={
                "model": self.config.get("llm", {}).get("model", "gpt-4"),
                "temperature": self.config.get("llm", {}).get("temperature", 0.3)
            }
        )

        groupchat = autogen.GroupChat(
            agents=[user_proxy, cleaning_agent, detection_agent, report_agent],
            messages=[],
            max_round=10
        )

        manager = autogen.GroupChatManager(groupchat=groupchat)

        user_proxy.initiate_chat(
            manager,
            message=f"""执行物流异常分析任务:
            1. 读取并清洗 {input_file or 'data/input/'} 中的CSV数据
            2. 检测72小时未更新的异常订单
            3. 对异常订单进行分类（海关扣留、天气延误、丢件等）
            4. 生成Markdown和Excel格式的周报
            5. 发送邮件报告
            """
        )

        return {"status": "AutoGen workflow initiated"}

    def validate_configuration(self) -> Dict[str, Any]:
        logger.info("Validating system configuration...")

        validation_results = {
            "overall_valid": True,
            "components": {}
        }

        email_validation = self.email_service.validate_config()
        validation_results["components"]["email"] = email_validation
        if not email_validation["is_valid"]:
            validation_results["overall_valid"] = False

        if not os.path.exists(self.output_dir):
            try:
                os.makedirs(self.output_dir, exist_ok=True)
                validation_results["components"]["output_dir"] = {"valid": True}
            except Exception as e:
                validation_results["components"]["output_dir"] = {
                    "valid": False,
                    "error": str(e)
                }
                validation_results["overall_valid"] = False

        api_key = os.getenv("OPENAI_API_KEY")
        if api_key:
            validation_results["components"]["openai"] = {"valid": True}
        else:
            validation_results["components"]["openai"] = {
                "valid": False,
                "warning": "OPENAI_API_KEY not set - LLM features will use rule-based fallback"
            }

        return validation_results

    def generate_sample_data(self, output_path: str, num_records: int = 100) -> str:
        logger.info(f"Generating {num_records} sample records...")

        import random
        from datetime import datetime, timedelta

        statuses = ['processing', 'shipped', 'in_transit', 'delivered', 'exception']
        notes_templates = [
            '海关扣留，需要补充文件',
            '台风天气延误配送',
            '客户联系不上，尝试重新派送',
            '地址不详细，无法送达',
            '客户拒收，要求退货',
            '包裹丢失，联系快递公司',
            '清关中，预计3天完成',
            '',
            '',
            ''
        ]

        data = []
        base_time = datetime.now()

        for i in range(num_records):
            order_id = f"ORD{str(i+1).zfill(6)}"
            status = random.choice(statuses)
            created_at = (base_time - timedelta(days=random.randint(1, 10))).strftime("%Y-%m-%d %H:%M:%S")
            notes = random.choice(notes_templates)

            data.append({
                'order_id': order_id,
                'status': status,
                'created_at': created_at,
                'notes': notes,
                'customer_name': f"Customer_{i+1}",
                'phone': f"138{random.randint(10000000, 99999999)}",
                'address': f"Address_{random.randint(1, 100)}",
                'price': round(random.uniform(50, 500), 2)
            })

        df = pd.DataFrame(data)
        df.to_csv(output_path, index=False)
        logger.info(f"Sample data saved to: {output_path}")

        return output_path


def main():
    import argparse

    parser = argparse.ArgumentParser(description="Logistics Exception Agent System")
    parser.add_argument("--config", default="config.yaml", help="Configuration file path")
    parser.add_argument("--input", help="Input CSV file path")
    parser.add_argument("--no-email", action="store_true", help="Disable email notification")
    parser.add_argument("--autogen", action="store_true", help="Use AutoGen orchestration")
    parser.add_argument("--validate", action="store_true", help="Validate configuration only")
    parser.add_argument("--generate-sample", action="store_true", help="Generate sample data")
    parser.add_argument("--num-records", type=int, default=100, help="Number of sample records")

    args = parser.parse_args()

    system = LogisticsExceptionAgentSystem(config_path=args.config)

    if args.validate:
        result = system.validate_configuration()
        print("\nValidation Results:")
        print(yaml.dump(result, default_flow_style=False))
        return

    if args.generate_sample:
        input_dir = system.data_config.get('input_dir', 'data/input')
        os.makedirs(input_dir, exist_ok=True)
        output_path = os.path.join(input_dir, f"sample_data_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv")
        system.generate_sample_data(output_path, args.num_records)
        print(f"\nSample data generated: {output_path}")
        return

    if args.autogen:
        result = system.run_with_autogen(input_file=args.input)
    else:
        result = system.run(input_file=args.input, send_email=not args.no_email)

    if result.get("success"):
        print("\n✅ Pipeline completed successfully!")
        print(f"Total duration: {result.get('total_duration_seconds', 0):.2f} seconds")
    else:
        print(f"\n❌ Pipeline failed: {result.get('error')}")


if __name__ == "__main__":
    main()