import pandas as pd
import numpy as np
from typing import Dict, List, Any, Optional
from datetime import datetime, timedelta
import logging
import json
from langchain_openai import ChatOpenAI
from langchain.prompts import PromptTemplate
from langchain.chains import LLMChain
import os

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class AnomalyDetectionAgent:
    def __init__(self, config: Dict[str, Any]):
        self.name = config.get("name", "AnomalyDetectionAgent")
        self.description = config.get("description", "Anomaly Detection Agent")
        self.threshold_hours = config.get("threshold_hours", 72)
        self.llm_model = config.get("llm_model", "gpt-4")
        self.temperature = config.get("temperature", 0.3)
        self.anomaly_categories = config.get("anomaly_categories", [
            "海关扣留", "天气延误", "丢件", "地址错误", "客户拒收", "其他"
        ])

        api_key = os.getenv("OPENAI_API_KEY")
        if api_key:
            self.llm = ChatOpenAI(
                model=self.llm_model,
                temperature=self.temperature,
                api_key=api_key
            )
            logger.info(f"{self.name} initialized with LLM: {self.llm_model}")
        else:
            self.llm = None
            logger.warning(f"{self.name} initialized without LLM (no API key)")

    def detect_anomalies(self, df: pd.DataFrame) -> Dict[str, Any]:
        logger.info(f"Starting anomaly detection for {len(df)} records")

        detection_report = {
            "total_orders": len(df),
            "anomalies_detected": 0,
            "anomaly_details": [],
            "category_distribution": {},
            "recommendations": []
        }

        df_with_anomalies = self._identify_stuck_orders(df)
        detection_report["anomalies_detected"] = len(df_with_anomalies)

        if self.llm and len(df_with_anomalies) > 0:
            df_with_anomalies = self._classify_anomalies_with_llm(df_with_anomalies)
        else:
            df_with_anomalies = self._classify_anomalies_rule_based(df_with_anomalies)

        for category in self.anomaly_categories:
            count = len(df_with_anomalies[df_with_anomalies['anomaly_category'] == category])
            detection_report["category_distribution"][category] = count

        detection_report["anomaly_details"] = df_with_anomalies.to_dict('records')
        detection_report["recommendations"] = self._generate_recommendations(detection_report)

        logger.info(f"Anomaly detection completed. Found {detection_report['anomalies_detected']} anomalies")

        return {
            "detected_data": df_with_anomalies,
            "report": detection_report
        }

    def _identify_stuck_orders(self, df: pd.DataFrame) -> pd.DataFrame:
        logger.info("Identifying stuck orders (停滞超过72小时)")

        df_anomalies = df.copy()

        if 'status' not in df.columns or 'created_at' not in df.columns:
            logger.warning("Required columns not found for anomaly detection")
            return pd.DataFrame()

        active_statuses = ['processing', 'shipped', 'in_transit', 'pending']
        df_active = df_anomalies[df_anomalies['status'].str.lower().isin(active_statuses)]

        if 'created_at' in df_active.columns:
            try:
                df_active['created_at'] = pd.to_datetime(df_active['created_at'], errors='coerce')
                now = datetime.now()
                df_active['hours_elapsed'] = (now - df_active['created_at']).dt.total_seconds() / 3600
                df_active = df_active[df_active['hours_elapsed'] > self.threshold_hours]
            except Exception as e:
                logger.error(f"Error calculating time elapsed: {e}")

        return df_active

    def _classify_anomalies_with_llm(self, df: pd.DataFrame) -> pd.DataFrame:
        logger.info("Classifying anomalies using LLM")

        if 'notes' not in df.columns and 'remarks' not in df.columns:
            logger.warning("No notes/remarks column found for LLM classification")
            return self._classify_anomalies_rule_based(df)

        notes_col = 'notes' if 'notes' in df.columns else 'remarks'

        classification_prompt = PromptTemplate(
            input_variables=["order_id", "status", "notes"],
            template="""分析以下物流订单的异常原因：

订单ID: {order_id}
状态: {status}
备注: {notes}

异常类别: {categories}

请根据备注内容，判断该异常订单的最可能原因。只需返回一个类别名称。
"""
        )

        chain = LLMChain(llm=self.llm, prompt=classification_prompt)

        categories_str = ", ".join(self.anomaly_categories)

        classifications = []
        for idx, row in df.iterrows():
            try:
                notes = str(row.get(notes_col, '无备注')) if pd.notna(row.get(notes_col)) else '无备注'
                response = chain.run({
                    "order_id": row.get('order_id', 'Unknown'),
                    "status": row.get('status', 'Unknown'),
                    "notes": notes,
                    "categories": categories_str
                })
                category = response.strip()
                if category not in self.anomaly_categories:
                    category = "其他"
                classifications.append(category)
            except Exception as e:
                logger.error(f"LLM classification error for order {row.get('order_id')}: {e}")
                classifications.append("其他")

        df['anomaly_category'] = classifications
        return df

    def _classify_anomalies_rule_based(self, df: pd.DataFrame) -> pd.DataFrame:
        logger.info("Classifying anomalies using rule-based approach")

        if 'notes' not in df.columns and 'remarks' not in df.columns:
            df['anomaly_category'] = '其他'
            return df

        notes_col = 'notes' if 'notes' in df.columns else 'remarks'

        def classify_rule_based(notes):
            if pd.isna(notes):
                return "其他"

            notes_lower = str(notes).lower()

            if any(keyword in notes_lower for keyword in ['海关', 'customs', '清关']):
                return "海关扣留"
            elif any(keyword in notes_lower for keyword in ['天气', 'weather', '台风', '暴雨', '雪']):
                return "天气延误"
            elif any(keyword in notes_lower for keyword in ['丢失', 'lost', '丢件', '找不到']):
                return "丢件"
            elif any(keyword in notes_lower for keyword in ['地址', 'address', '错误', '无法送达']):
                return "地址错误"
            elif any(keyword in notes_lower for keyword in ['拒收', 'refuse', '客户拒']):
                return "客户拒收"
            else:
                return "其他"

        df['anomaly_category'] = df[notes_col].apply(classify_rule_based)
        return df

    def _generate_recommendations(self, report: Dict) -> List[Dict[str, str]]:
        recommendations = []

        category_dist = report["category_distribution"]

        if category_dist.get("海关扣留", 0) > 0:
            recommendations.append({
                "category": "海关扣留",
                "recommendation": "建议联系报关行核查货物申报信息，准备所需文件加速清关流程"
            })

        if category_dist.get("天气延误", 0) > 0:
            recommendations.append({
                "category": "天气延误",
                "recommendation": "建议等待天气好转后继续追踪，必要时通知客户预计延迟时间"
            })

        if category_dist.get("丢件", 0) > 0:
            recommendations.append({
                "category": "丢件",
                "recommendation": "建议立即联系物流提供商查询包裹下落，必要时启动赔偿流程"
            })

        if category_dist.get("地址错误", 0) > 0:
            recommendations.append({
                "category": "地址错误",
                "recommendation": "建议联系客户确认正确地址，重新安排配送"
            })

        if category_dist.get("客户拒收", 0) > 0:
            recommendations.append({
                "category": "客户拒收",
                "recommendation": "建议了解客户拒收原因，沟通解决方案"
            })

        if len(recommendations) == 0:
            recommendations.append({
                "category": "总体",
                "recommendation": "继续监控所有异常订单，定期更新处理进度"
            })

        return recommendations

    def analyze_trends(self, historical_data: pd.DataFrame) -> Dict[str, Any]:
        if len(historical_data) == 0:
            return {"trend": "stable", "insights": []}

        trends = {
            "total_anomalies": len(historical_data),
            "daily_average": len(historical_data) / max(len(historical_data.groupby('date')), 1),
            "top_categories": historical_data['anomaly_category'].value_counts().head(5).to_dict()
        }

        return trends

    def get_priority_orders(self, df: pd.DataFrame, top_n: int = 10) -> pd.DataFrame:
        if 'hours_elapsed' not in df.columns:
            return df.head(top_n)

        return df.nlargest(top_n, 'hours_elapsed')[['order_id', 'status', 'hours_elapsed', 'anomaly_category', 'notes']]