"""
Epic 4 Consumer: Interview Consumer (유저 응답 데몬)
===================================================
유저가 프론트엔드를 통해 Spring Boot 서버로 응답(문자열)을 전송하면,
Spring Boot는 이 응답을 `agent.interview.queue` RabbitMQ 채널로 발행합니다.
이 스크립트는 해당 큐를 리스닝하다가, 멈춰선 LangGraph 프로세스를 재개(Resume)시킵니다.
"""
import os
import pika
import json
import traceback

from src.utils.settings import settings
from src.utils.status_logger import status_logger, logger

def process_user_answer(job_id: str, user_answer: str):
    """
    RabbitMQ 채널에서 꺼낸 유저 응답을 바탕으로 LangGraph Checkpoint를 찾아
    Resume(재개) 트리거를 쏘아주는 로직입니다.
    
    [주의] 
    이 모듈은 LangGraph의 `workflow.py`가 완성된 이후 구현됩니다.
    여기서는 해당 진입 함수(`resume_graph`)를 import 하여 호출하는 껍데기만 마련해둡니다.
    """
    logger.info(f"[{job_id}] 📨 [InterviewConsumer] 유저 답변 수신: {user_answer}")
    status_logger.push_log(job_id, "ANALYZING", "✅ 유저 답변이 성공적으로 AI 엔진에 전달되었습니다. 렌더링을 재개합니다...")
    
    try:
        # TODO: 추후 Task 4.3에서 구현될 workflow.py 의 재개 로직 호출
        from src.agent.workflow import resume_agent_workflow
        
        # 워크플로우를 resume하면서 user_answer를 주입
        resume_agent_workflow(job_id, user_answer)
        
    except Exception as e:
        logger.error(f"[{job_id}] ❌ 랭그래프 Resume 중 치명적 오류: {e}")
        logger.error(traceback.format_exc())
        status_logger.push_log(job_id, "FAILED", f"❌ 유저 답변을 처리하는 도중 엔진 에러가 발생했습니다: {e}")

def start_interview_consumer():
    """RabbitMQ `agent.interview.queue` 데몬 루프"""
    connection = None
    try:
        parameters = pika.URLParameters(settings.amqp_url)
        connection = pika.BlockingConnection(parameters)
        channel = connection.channel()

        # 큐 선언 (Spring Boot 서버의 RabbitMQConfig와 매칭되어야 함)
        queue_name = "agent.interview.queue"
        channel.queue_declare(
            queue=queue_name, 
            durable=True,
            arguments={
                "x-queue-mode": "lazy",
                "x-dead-letter-exchange": "studio.dlx",
                "x-dead-letter-routing-key": f"{queue_name}.dlq"
            }
        )

        def callback(ch, method, properties, body):
            try:
                payload = json.loads(body.decode("utf-8"))
                job_id = payload.get("job_id")
                user_answer = payload.get("answer")
                
                if not job_id or not user_answer:
                    logger.warning(f"[InterviewConsumer] 잘못된 메시지 스펙 무시: {payload}")
                else:
                    process_user_answer(job_id, user_answer)
                    
                ch.basic_ack(delivery_tag=method.delivery_tag)
                
            except Exception as e:
                logger.error(f"[InterviewConsumer] 메시지 처리 실패: {str(e)}")
                ch.basic_nack(delivery_tag=method.delivery_tag, requeue=False)

        channel.basic_qos(prefetch_count=1)
        channel.basic_consume(queue=queue_name, on_message_callback=callback)

        logger.info(f"[*] Interview Consumer 데몬 대기열 진입 완료 -> {queue_name} 큐 리스닝 중...")
        channel.start_consuming()

    except Exception as e:
        logger.error(f"[InterviewConsumer] RabbitMQ 연결 오류: {e}")
    finally:
        if connection and not connection.is_closed:
            connection.close()

# 직접 실행용 엔트리 포인트
if __name__ == "__main__":
    start_interview_consumer()
