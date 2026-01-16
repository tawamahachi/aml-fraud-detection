import pandas as pd
import numpy as np
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import (classification_report, confusion_matrix, roc_auc_score,precision_recall_curve, average_precision_score, roc_curve)
import matplotlib.pyplot as plt
import seaborn as sns
import joblib
import json
from datetime import datetime
from typing import Dict, List, Tuple
import warnings
warnings.filterwarnings('ignore')

class IsolationForestDetector:
    """
    Isolation Forest-based anomaly detector for fraud detection.
    This serves as the first line of defense in the AML system.
    """
    
    def __init__(self, 
                 n_estimators: int = 200,
                 contamination: float = 0.05,
                 max_samples: int = 256,
                 random_state: int = 42):
        """
        Initialize Isolation Forest detector
        
        Args:
            n_estimators: Number of trees in the forest
            contamination: Expected proportion of anomalies (fraud rate)
            max_samples: Number of samples to draw for each tree
            random_state: Random seed for reproducibility
        """
        self.n_estimators = n_estimators
        self.contamination = contamination
        self.max_samples = max_samples
        self.random_state = random_state
        
        # Initialize model and scaler
        self.model = IsolationForest(
            n_estimators=n_estimators,
            contamination=contamination,
            max_samples=max_samples,
            random_state=random_state,
            n_jobs=-1,  # Use all CPU cores
            verbose=0
        )
        
        self.scaler = StandardScaler()
        
        # Store feature names and metadata
        self.feature_names = None
        self.training_date = None
        self.training_stats = {}
        
    def fit(self, X: pd.DataFrame, feature_names: List[str] = None):
        """
        Train the Isolation Forest on clean transaction data
        
        Args:
            X: Feature matrix (should contain only legitimate transactions)
            feature_names: List of feature column names
        """
        print("="*60)
        print("TRAINING ISOLATION FOREST ANOMALY DETECTOR")
        print("="*60)
        
        # Store feature names
        if feature_names is None:
            self.feature_names = X.columns.tolist()
        else:
            self.feature_names = feature_names
        
        print(f"\n📊 Training data shape: {X.shape}")
        print(f"   - Samples: {X.shape[0]:,}")
        print(f"   - Features: {X.shape[1]}")
        
        # Select only the features we want
        X_selected = X[self.feature_names].copy()
        
        # Handle missing values
        X_selected = X_selected.fillna(0)
        
        # Store training statistics
        self.training_stats = {
            'n_samples': len(X_selected),
            'n_features': len(self.feature_names),
            'feature_means': X_selected.mean().to_dict(),
            'feature_stds': X_selected.std().to_dict()
        }
        
        print("\n🔄 Scaling features...")
        # Fit scaler and transform data
        X_scaled = self.scaler.fit_transform(X_selected)
        
        print("🌲 Training Isolation Forest...")
        print(f"   - Number of trees: {self.n_estimators}")
        print(f"   - Contamination: {self.contamination}")
        print(f"   - Max samples per tree: {self.max_samples}")
        
        # Train the model
        self.model.fit(X_scaled)
        
        # Store training date
        self.training_date = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        
        print("\n✅ Training complete!")
        print(f"   - Training date: {self.training_date}")
        
        # Get anomaly scores on training data for threshold calibration
        train_scores = self.model.score_samples(X_scaled)
        self.training_stats['score_mean'] = float(np.mean(train_scores))
        self.training_stats['score_std'] = float(np.std(train_scores))
        self.training_stats['score_min'] = float(np.min(train_scores))
        self.training_stats['score_max'] = float(np.max(train_scores))
        
        print(f"\n📈 Training score statistics:")
        print(f"   - Mean: {self.training_stats['score_mean']:.4f}")
        print(f"   - Std:  {self.training_stats['score_std']:.4f}")
        print(f"   - Min:  {self.training_stats['score_min']:.4f}")
        print(f"   - Max:  {self.training_stats['score_max']:.4f}")
        
        return self
    
    def predict(self, X: pd.DataFrame) -> Tuple[np.ndarray, np.ndarray]:
        """
        Predict anomalies on new transactions
        
        Args:
            X: Feature matrix
            
        Returns:
            Tuple of (predictions, anomaly_scores)
            - predictions: 1 for anomaly (fraud), 0 for normal
            - anomaly_scores: Normalized anomaly scores (0-1, higher = more anomalous)
        """
        # Select features
        X_selected = X[self.feature_names].copy()
        X_selected = X_selected.fillna(0)
        
        # Scale features
        X_scaled = self.scaler.transform(X_selected)
        
        # Get predictions (-1 for anomaly, 1 for normal)
        predictions_raw = self.model.predict(X_scaled)
        
        # Convert to binary (1 for anomaly, 0 for normal)
        predictions = (predictions_raw == -1).astype(int)
        
        # Get anomaly scores (lower = more anomalous)
        raw_scores = self.model.score_samples(X_scaled)
        
        # Normalize scores to 0-1 range (higher = more anomalous)
        # Using training data statistics for normalization
        anomaly_scores = self._normalize_scores(raw_scores)
        
        return predictions, anomaly_scores
    
    def _normalize_scores(self, raw_scores: np.ndarray) -> np.ndarray:
        """
        Normalize anomaly scores to 0-1 range
        
        Args:
            raw_scores: Raw anomaly scores from Isolation Forest
            
        Returns:
            Normalized scores (0-1, higher = more anomalous)
        """
        # Isolation Forest scores are negative (more negative = more anomalous)
        # We'll invert and normalize them
        
        min_score = self.training_stats['score_min']
        max_score = self.training_stats['score_max']
        
        # Invert so that anomalies have higher scores
        inverted = -raw_scores
        
        # Normalize to 0-1
        normalized = (inverted - (-max_score)) / ((-min_score) - (-max_score))
        
        # Clip to [0, 1]
        normalized = np.clip(normalized, 0, 1)
        
        return normalized
    
    def evaluate(self, X: pd.DataFrame, y_true: np.ndarray, threshold: float = 0.5) -> Dict:
        """
        Evaluate model performance
        
        Args:
            X: Feature matrix
            y_true: True labels (0 for legitimate, 1 for fraud)
            threshold: Anomaly score threshold for classification
            
        Returns:
            Dictionary with evaluation metrics
        """
        print("\n" + "="*60)
        print("EVALUATING MODEL PERFORMANCE")
        print("="*60)
        
        # Get predictions and scores
        predictions, anomaly_scores = self.predict(X)
        
        # Apply threshold to scores for binary classification
        predictions_threshold = (anomaly_scores >= threshold).astype(int)
        
        # Calculate metrics
        from sklearn.metrics import (accuracy_score, precision_score, recall_score, 
                                     f1_score, roc_auc_score, average_precision_score)
        
        metrics = {
            'threshold': threshold,
            'accuracy': accuracy_score(y_true, predictions_threshold),
            'precision': precision_score(y_true, predictions_threshold, zero_division=0),
            'recall': recall_score(y_true, predictions_threshold),
            'f1_score': f1_score(y_true, predictions_threshold, zero_division=0),
            'roc_auc': roc_auc_score(y_true, anomaly_scores),
            'pr_auc': average_precision_score(y_true, anomaly_scores)
        }
        
        print(f"\n📊 Performance Metrics (Threshold: {threshold})")
        print(f"   - Accuracy:  {metrics['accuracy']:.4f}")
        print(f"   - Precision: {metrics['precision']:.4f}")
        print(f"   - Recall:    {metrics['recall']:.4f}")
        print(f"   - F1 Score:  {metrics['f1_score']:.4f}")
        print(f"   - ROC AUC:   {metrics['roc_auc']:.4f}")
        print(f"   - PR AUC:    {metrics['pr_auc']:.4f}")
        
        # Confusion matrix
        cm = confusion_matrix(y_true, predictions_threshold)
        print(f"\n📋 Confusion Matrix:")
        print(f"   True Negatives:  {cm[0, 0]:,}")
        print(f"   False Positives: {cm[0, 1]:,}")
        print(f"   False Negatives: {cm[1, 0]:,}")
        print(f"   True Positives:  {cm[1, 1]:,}")
        
        # Calculate business metrics
        total_fraud = y_true.sum()
        detected_fraud = cm[1, 1]
        false_alarms = cm[0, 1]
        
        print(f"\n💼 Business Metrics:")
        print(f"   - Total Fraud Cases: {total_fraud:,}")
        print(f"   - Detected Fraud: {detected_fraud:,} ({detected_fraud/total_fraud*100:.1f}%)")
        print(f"   - False Alarms: {false_alarms:,} ({false_alarms/len(y_true)*100:.2f}%)")
        
        metrics['confusion_matrix'] = cm.tolist()
        metrics['total_fraud'] = int(total_fraud)
        metrics['detected_fraud'] = int(detected_fraud)
        metrics['false_alarms'] = int(false_alarms)
        
        return metrics
    
    def plot_performance(self, X: pd.DataFrame, y_true: np.ndarray, save_path: str = None):
        """
        Create performance visualization plots
        
        Args:
            X: Feature matrix
            y_true: True labels
            save_path: Path to save the plot (optional)
        """
        predictions, anomaly_scores = self.predict(X)
        
        fig, axes = plt.subplots(2, 2, figsize=(15, 12))
        
        # 1. Anomaly Score Distribution
        ax = axes[0, 0]
        ax.hist(anomaly_scores[y_true == 0], bins=50, alpha=0.6, label='Legitimate', color='green', density=True)
        ax.hist(anomaly_scores[y_true == 1], bins=50, alpha=0.6, label='Fraud', color='red', density=True)
        ax.axvline(0.5, color='black', linestyle='--', label='Default Threshold (0.5)')
        ax.set_xlabel('Anomaly Score')
        ax.set_ylabel('Density')
        ax.set_title('Anomaly Score Distribution')
        ax.legend()
        ax.grid(True, alpha=0.3)
        
        # 2. ROC Curve
        from sklearn.metrics import roc_curve
        ax = axes[0, 1]
        fpr, tpr, _ = roc_curve(y_true, anomaly_scores)
        roc_auc = roc_auc_score(y_true, anomaly_scores)
        ax.plot(fpr, tpr, color='darkorange', lw=2, label=f'ROC curve (AUC = {roc_auc:.3f})')
        ax.plot([0, 1], [0, 1], color='navy', lw=2, linestyle='--', label='Random')
        ax.set_xlabel('False Positive Rate')
        ax.set_ylabel('True Positive Rate')
        ax.set_title('ROC Curve')
        ax.legend(loc="lower right")
        ax.grid(True, alpha=0.3)
        
        # 3. Precision-Recall Curve
        ax = axes[1, 0]
        precision, recall, thresholds = precision_recall_curve(y_true, anomaly_scores)
        pr_auc = average_precision_score(y_true, anomaly_scores)
        ax.plot(recall, precision, color='blue', lw=2, label=f'PR curve (AUC = {pr_auc:.3f})')
        ax.set_xlabel('Recall')
        ax.set_ylabel('Precision')
        ax.set_title('Precision-Recall Curve')
        ax.legend()
        ax.grid(True, alpha=0.3)
        
        # 4. Confusion Matrix
        from sklearn.metrics import confusion_matrix
        ax = axes[1, 1]
        predictions_threshold = (anomaly_scores >= 0.5).astype(int)
        cm = confusion_matrix(y_true, predictions_threshold)
        sns.heatmap(cm, annot=True, fmt='d', cmap='Blues', ax=ax)
        ax.set_xlabel('Predicted')
        ax.set_ylabel('Actual')
        ax.set_title('Confusion Matrix (Threshold=0.5)')
        ax.set_xticklabels(['Legitimate', 'Fraud'])
        ax.set_yticklabels(['Legitimate', 'Fraud'])
        
        plt.tight_layout()
        
        if save_path:
            plt.savefig(save_path, dpi=300, bbox_inches='tight')
            print(f"\n📊 Performance plots saved to: {save_path}")
        
        plt.show()
    
    def find_optimal_threshold(self, X: pd.DataFrame, y_true: np.ndarray, 
                               metric: str = 'f1') -> float:
        """
        Find optimal threshold for classification
        
        Args:
            X: Feature matrix
            y_true: True labels
            metric: Metric to optimize ('f1', 'precision', 'recall')
            
        Returns:
            Optimal threshold value
        """
        _, anomaly_scores = self.predict(X)
        
        # Try different thresholds
        thresholds = np.linspace(0, 1, 100)
        best_threshold = 0.5
        best_score = 0
        
        from sklearn.metrics import f1_score, precision_score, recall_score
        
        for threshold in thresholds:
            predictions = (anomaly_scores >= threshold).astype(int)
            
            if metric == 'f1':
                score = f1_score(y_true, predictions, zero_division=0)
            elif metric == 'precision':
                score = precision_score(y_true, predictions, zero_division=0)
            elif metric == 'recall':
                score = recall_score(y_true, predictions, zero_division=0)
            
            if score > best_score:
                best_score = score
                best_threshold = threshold
        
        print(f"\n🎯 Optimal threshold for {metric}: {best_threshold:.4f}")
        print(f"   - {metric.capitalize()}: {best_score:.4f}")
        
        return best_threshold
    
    def save(self, filepath: str):
        """Save model to disk"""
        model_data = {
            'model': self.model,
            'scaler': self.scaler,
            'feature_names': self.feature_names,
            'training_date': self.training_date,
            'training_stats': self.training_stats,
            'hyperparameters': {
                'n_estimators': self.n_estimators,
                'contamination': self.contamination,
                'max_samples': self.max_samples,
                'random_state': self.random_state
            }
        }
        
        joblib.dump(model_data, filepath)
        print(f"\n💾 Model saved to: {filepath}")
    
    @classmethod
    def load(cls, filepath: str):
        """Load model from disk"""
        model_data = joblib.load(filepath)
        
        # Create new instance
        detector = cls(
            n_estimators=model_data['hyperparameters']['n_estimators'],
            contamination=model_data['hyperparameters']['contamination'],
            max_samples=model_data['hyperparameters']['max_samples'],
            random_state=model_data['hyperparameters']['random_state']
        )
        
        # Restore saved components
        detector.model = model_data['model']
        detector.scaler = model_data['scaler']
        detector.feature_names = model_data['feature_names']
        detector.training_date = model_data['training_date']
        detector.training_stats = model_data['training_stats']
        
        print(f"✅ Model loaded from: {filepath}")
        print(f"   - Training date: {detector.training_date}")
        print(f"   - Features: {len(detector.feature_names)}")
        
        return detector


if __name__ == "__main__":
    print("\n" + "="*60)
    print("ISOLATION FOREST DETECTOR - TRAINING SCRIPT")
    print("="*60)
    
    # This is a placeholder - we'll run the full training in a separate script
    print("\nThis module is ready to use!")
    print("Run the training script to train the model.")